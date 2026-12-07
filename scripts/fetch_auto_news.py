#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pick For You (骰揀) — Daily Automated Hong Kong Food & Restaurant News Fetcher
Fetches fresh Hong Kong dining news, new restaurant openings, limited-time menus,
and dining promos via public Google News HK RSS + weekly FEHD newly licensed shops.

Zero external dependencies (Python 3 stdlib only).
Outputs: auto-news.js in the repository root.
"""

import base64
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
WEEKLY_OPENINGS_PATH = os.path.join(REPO_DIR, "scripts", "weekly_new_openings.json")

HK_TZ = datetime.timezone(datetime.timedelta(hours=8))

RSS_QUERIES = [
    ("new_item", "香港 新餐廳 OR 新店開業 OR 過江龍 美食 when:14d"),
    ("promo", "香港 餐廳 優惠 OR 自助餐優惠 OR 餐飲優惠 OR 買一送一 美食 when:14d"),
    ("limited", "香港 期間限定 OR 新登場 OR 新品 餐廳 OR 麥當勞 OR 壽司郎 OR 譚仔 OR 大家樂 OR KFC when:14d"),
    ("new_item", "香港 搵食 OR 美食推介 OR 餐廳推介 OR 開張 餐廳 when:14d"),
]

# Positive dining relevance tokens (at least one must appear)
POSITIVE_FOOD_KEYWORDS = [
    "餐廳", "美食", "食店", "自助餐", "buffet", "過江龍", "搵食", "甜品", "芭菲",
    "咖啡", "cafe", "拉麵", "壽司", "燒肉", "火鍋", "放題", "點心", "茶餐廳", "冰室",
    "米線", "漢堡", "麥當勞", "壽司郎", "譚仔", "大家樂", "大快活", "kfc", "薩莉亞",
    "牛角", "太興", "飲茶", "午市", "晚市", "下午茶", "餐飲", "美食街", "小食",
    "海鮮", "牛扒", "生蠔", "放題", "放題", "麵包", "烘焙", "薄餅", "pizza",
    "冬日限定", "聯乘", "試業", "開業", "開張", "新登場", "食評", "宵夜", "大排檔",
    "燒鵝", "雲吞麵", "車仔麵", "酒樓", "酒家", "居酒屋", "omakase", "放題",
]

# Negative non-dining / negative-news / overseas travel filters
NEGATIVE_KEYWORDS = [
    "食物中毒", "食安中心", "停售", "回收", "檢控", "罰款", "拘捕", "判監", "傷亡",
    "火警", "火災", "斬人", "襲擊", "清盤", "欠薪", "倒閉", "執笠", "結業潮", "全線結業",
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
    "Time Out Hong Kong": 9,
    "新假期": 9,
    "假期日常": 9,
    "新Monday": 8,
    "香港01": 8,
    "星島頭條": 7,
    "香港經濟日報HKET": 7,
    "明報新聞網": 7,
    "Yahoo": 6,
    "橙新聞": 5,
    "香港文匯報": 5,
    "AM730": 6,
    "am730": 6,
}

KNOWN_BRANDS = [
    "麥當勞", "壽司郎", "譚仔三哥", "譚仔雲南米線", "譚仔", "Yakiniku Like",
    "大家樂", "大快活", "KFC", "肯德基", "吉野家", "Sukiya", "薩莉亞",
    "牛角", "牛繁", "溫野菜", "牛涮鍋", "牛大人", "一鼎", "甘牌燒鵝",
    "太興", "敏華冰廳", "牛奶冰室", "美心MX", "一粥麵", "元氣壽司", "爭鮮",
    "海港城", "Stage IGC", "AIRSIDE", "圍方", "啟德零售館", "朗豪坊", "時代廣場", "K11",
    "星巴克", "Starbucks", "Shake Shack", "Five Guys", "MOS Burger", "Pizza Hut", "必勝客",
    "海底撈", "太二", "農耕記", "霸王茶姬", "喜茶", "CHAGEE", "Bakehouse",
    "Hashtag B", "萬怡酒店", "嘉里酒店", "W酒店", "半島酒店", "文華東方",
    "四季酒店", "朗廷酒店", "逸東酒店", "港島香格里拉", "九龍香格里拉",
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


def clean_text(text):
    s = html.unescape(str(text or ""))
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    # Replace ASCII quotes to keep inline HTML/JS attributes rock-solid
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
    # Also trim trailing " - Some Media" patterns
    m = re.match(r"^(.*)\s+-\s+[^\-]{2,26}$", t)
    if m and len(m.group(1)) >= 10:
        t = m.group(1).strip()
    # Trim noisy timestamp tails like "(11:26) - 20261205 - 熱點"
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
    # Must contain Traditional Chinese characters
    if not re.search(r"[\u4e00-\u9fff]{4,}", title):
        return False
    # Reject unwanted topics
    for neg in NEGATIVE_KEYWORDS:
        if neg in low:
            return False
    # Must contain at least one positive dining keyword
    for pos in POSITIVE_FOOD_KEYWORDS:
        if pos in low:
            return True
    return False


def classify_article(title, query_hint):
    low = title.lower()
    if any(k in low for k in ["買1送1", "買一送一", "折", "優惠", "早鳥", "半價", "免費派", "派$", "低至$", "任食", "生日優惠", "著數", "買1桶"]):
        return "promo", "💰 著數優惠", "bg-emerald-400 text-black"
    if any(k in low for k in ["期間限定", "冬日限定", "聯乘", "限定", "新登場", "第二浪", "第2彈", "驚喜", "聖誕限定"]):
        return "limited", "🔥 期間限定", "bg-rose-500 text-white"
    if any(k in low for k in ["新餐廳", "新店", "試業", "開業", "開張", "過江龍", "登陸", "進駐", "美食街", "新品", "新推", "推介", "必食", "美食逾"]):
        return "new_item", "🆕 新推餐點", "bg-amber-400 text-black"
    if query_hint == "promo":
        return "promo", "💰 著數優惠", "bg-emerald-400 text-black"
    if query_hint == "limited":
        return "limited", "🔥 期間限定", "bg-rose-500 text-white"
    return "new_item", "🆕 新推餐點", "bg-amber-400 text-black"


def detect_brand(title, news_type):
    low = title.lower()
    for b in KNOWN_BRANDS:
        if b.lower() in low:
            return b
    # Extract brand inside Chinese quotation marks e.g. 「牛繁」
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
    return f"自動更新 • {source_name}" if source_name else "新店情報"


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


def wrap_cjk_lines(text, max_units=17.5, max_lines=3):
    lines = []
    cur = ""
    units = 0.0
    for ch in text:
        w = 1.0 if ord(ch) > 127 else 0.56
        if units + w > max_units and cur:
            lines.append(cur)
            if len(lines) >= max_lines:
                lines[-1] = lines[-1][:-1] + "…"
                return lines
            cur = ch
            units = w
        else:
            cur += ch
            units += w
    if cur:
        lines.append(cur)
    return lines[:max_lines]


def build_editorial_svg_data_uri(news_type, brand, district, title, source_name, update_time):
    """Creates a clean, copyright-safe, high-DPI editorial poster SVG matching Pick For You's UI."""
    palettes = {
        "new_item": {
            "bg": "#FAF6F0",
            "bg2": "#F3EAE0",
            "accent": "#E84A27",
            "ink": "#1C1917",
            "muted": "#78716C",
            "pill_bg": "#E84A27",
            "pill_fg": "#FFFFFF",
            "kicker": "NEW OPENING & MENU",
            "badge": "新推情報",
        },
        "promo": {
            "bg": "#F2F8F5",
            "bg2": "#E4F1EA",
            "accent": "#0F766E",
            "ink": "#132A26",
            "muted": "#52726C",
            "pill_bg": "#0F766E",
            "pill_fg": "#FFFFFF",
            "kicker": "DINING DEALS & OFFERS",
            "badge": "著數優惠",
        },
        "limited": {
            "bg": "#1B1917",
            "bg2": "#292524",
            "accent": "#E84A27",
            "ink": "#FAF8F5",
            "muted": "#A8A29E",
            "pill_bg": "#E84A27",
            "pill_fg": "#FFFFFF",
            "kicker": "LIMITED EDITION PICK",
            "badge": "期間限定",
        },
    }
    p = palettes.get(news_type, palettes["new_item"])
    title_lines = wrap_cjk_lines(title, max_units=17.5, max_lines=3)
    # Render headline vertically centered
    start_y = 200 if len(title_lines) <= 2 else 182
    line_gap = 50
    title_svg = []
    for idx, ln in enumerate(title_lines):
        esc_ln = html.escape(ln, quote=True)
        title_svg.append(
            f'<text x="52" y="{start_y + idx * line_gap}" fill="{p["ink"]}" '
            f'font-size="34" font-weight="800" font-family="PingFang HK, Noto Sans TC, Microsoft JhengHei, sans-serif">{esc_ln}</text>'
        )

    esc_brand = html.escape(brand[:14], quote=True)
    esc_dist = html.escape(district[:10], quote=True)
    esc_source = html.escape((source_name or "香港飲食快訊")[:16], quote=True)
    esc_time = html.escape(update_time[:14], quote=True)
    esc_kicker = html.escape(p["kicker"], quote=True)

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 450" width="800" height="450">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{p["bg"]}"/>
      <stop offset="100%" stop-color="{p["bg2"]}"/>
    </linearGradient>
  </defs>
  <rect width="800" height="450" fill="url(#bg)"/>
  <rect x="0" y="0" width="12" height="450" fill="{p["accent"]}"/>
  <circle cx="715" cy="95" r="115" fill="{p["accent"]}" fill-opacity="0.08"/>
  <circle cx="745" cy="395" r="85" fill="{p["accent"]}" fill-opacity="0.06"/>

  <!-- Top editorial header -->
  <g transform="translate(52, 46)">
    <rect width="34" height="34" rx="8" fill="{p["accent"]}"/>
    <rect x="7" y="7" width="20" height="20" rx="4" fill="none" stroke="#FFFFFF" stroke-width="2"/>
    <circle cx="12.5" cy="12.5" r="1.7" fill="#FFFFFF"/>
    <circle cx="21.5" cy="12.5" r="1.7" fill="#FFFFFF"/>
    <circle cx="17" cy="17" r="1.7" fill="#FFFFFF"/>
    <circle cx="12.5" cy="21.5" r="1.7" fill="#FFFFFF"/>
    <circle cx="21.5" cy="21.5" r="1.7" fill="#FFFFFF"/>
    <text x="46" y="15" fill="{p["accent"]}" font-size="13" font-weight="800" letter-spacing="1.6" font-family="Inter, sans-serif">PICK FOR YOU • {esc_kicker}</text>
    <text x="46" y="33" fill="{p["muted"]}" font-size="14" font-weight="600" font-family="PingFang HK, Noto Sans TC, sans-serif">{esc_brand} · {esc_dist}</text>
  </g>

  <!-- Main headline -->
  {"".join(title_svg)}

  <!-- Divider & footer metadata -->
  <line x1="52" y1="362" x2="748" y2="362" stroke="{p["muted"]}" stroke-opacity="0.25" stroke-width="1.5"/>
  <rect x="52" y="380" width="104" height="32" rx="16" fill="{p["pill_bg"]}"/>
  <text x="104" y="401" text-anchor="middle" fill="{p["pill_fg"]}" font-size="14" font-weight="800" font-family="PingFang HK, Noto Sans TC, sans-serif">{p["badge"]}</text>
  <text x="172" y="401" fill="{p["muted"]}" font-size="15" font-weight="600" font-family="PingFang HK, Noto Sans TC, sans-serif">來源：{esc_source}</text>
  <text x="748" y="401" text-anchor="end" fill="{p["muted"]}" font-size="15" font-weight="700" font-family="Inter, PingFang HK, sans-serif">{esc_time}</text>
</svg>'''
    b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return "data:image/svg+xml;base64," + b64


def fetch_rss_items(query_str):
    url = (
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(query_str)
        + "&hl=zh-HK&gl=HK&ceid=HK:zh-Hant"
    )
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
            "Accept-Language": "zh-HK,zh-TW;q=0.9,en;q=0.5",
        },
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
        out.append(
            {
                "raw_title": raw_title,
                "source_name": source_name,
                "link": link,
                "pub_dt": parse_pub_date(pub_str),
            }
        )
    return out


def build_weekly_fehd_opening_article():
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

    # Only surface if updated within the last 14 days
    try:
        dt = datetime.datetime.strptime(updated_date, "%Y-%m-%d").replace(tzinfo=HK_TZ)
        if (datetime.datetime.now(HK_TZ) - dt).days > 14:
            return None
    except Exception:
        return None

    total_new = int(data.get("total_new") or len(shops))
    top_districts = data.get("top_districts") or []
    dist_summary = "、".join(top_districts[:3]) if top_districts else "全港各區"
    title = f"本週香港新開 {total_new} 間持牌食肆登場！{dist_summary}最多新店已同步入抽籤庫"
    sample_lines = [
        f"• 【{s['station']}】{s['name']}（{s['cuisine']} · {s['mall']}）"
        for s in shops[:12]
    ]
    desc = (
        f"系統已自動從香港政府食環署（FEHD）最新持牌食肆名錄同步本週新登場餐廳，"
        f"合共新增 {total_new} 間實名食店至 Pick For You 抽籤資料庫，現在即可一鍵抽中試新店！"
    )
    update_label = f"{dt.month}月{dt.day}日政府名錄"
    aid = "auto_news_fehd_" + updated_date.replace("-", "")
    return {
        "id": aid,
        "type": "new_item",
        "typeLabel": "🆕 新推餐點",
        "badgeColor": "bg-amber-400 text-black",
        "brand": "食環署新牌速報",
        "district": top_districts[0] if top_districts else "全港各區",
        "highlightTag": f"新增 {total_new} 間新店",
        "updateTime": update_label,
        "title": title,
        "desc": desc,
        "fullDetails": sample_lines,
        "imageUrl": build_editorial_svg_data_uri(
            "new_item", "全港新開持牌食肆", dist_summary, title, "食環署開放數據", update_label
        ),
        "sourceName": "香港政府開放數據 FEHD",
        "sourceUrl": "https://data.gov.hk/tc-data/dataset/hk-fehd-fehdlmis-restaurant-licences",
        "publishedAt": int(dt.timestamp() * 1000),
        "updatedAt": int(dt.timestamp() * 1000),
        "_isAutoNews": True,
    }


def main():
    now_hk = datetime.datetime.now(HK_TZ)
    candidates = []
    fetch_errors = 0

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
                # Favor fresher articles + reputable HK dining media
                rank_score = source_score * 2.0 - max(0.0, age_days) * 1.4
                candidates.append(
                    {
                        "title": title,
                        "source_name": it["source_name"] or "香港飲食快訊",
                        "link": it["link"],
                        "pub_dt": it["pub_dt"],
                        "news_type": news_type,
                        "type_label": type_label,
                        "badge_color": badge_color,
                        "rank_score": rank_score,
                    }
                )
        except Exception as e:
            fetch_errors += 1
            print(f"[WARN] RSS fetch failed for query ({hint_type}): {e}", file=sys.stderr)

    if not candidates:
        print("[WARN] No RSS candidates fetched; preserving existing auto-news.js", file=sys.stderr)
        sys.exit(0)

    # Sort by combined quality + freshness score first for clean deduplication
    candidates.sort(key=lambda x: (x["rank_score"], x["pub_dt"].timestamp()), reverse=True)

    deduped = []
    for cand in candidates:
        if any(is_similar_headline(cand["title"], kept["title"]) for kept in deduped):
            continue
        deduped.append(cand)

    # Balance across the 3 homepage tabs (up to 6 per category, max 18 total)
    buckets = {"new_item": [], "promo": [], "limited": []}
    for cand in deduped:
        t = cand["news_type"]
        if len(buckets[t]) < 6:
            buckets[t].append(cand)

    selected = buckets["new_item"] + buckets["promo"] + buckets["limited"]
    # Fill up to 18 if any bucket had fewer than 6
    if len(selected) < 18:
        selected_titles = {x["title"] for x in selected}
        for cand in deduped:
            if cand["title"] not in selected_titles:
                selected.append(cand)
                selected_titles.add(cand["title"])
                if len(selected) >= 18:
                    break

    # Sort final selected list newest-first
    selected.sort(key=lambda x: x["pub_dt"].timestamp(), reverse=True)

    articles = []

    # Optional exclusive weekly FEHD new openings roundup at the top
    fehd_article = build_weekly_fehd_opening_article()
    if fehd_article:
        articles.append(fehd_article)

    for c in selected:
        brand = detect_brand(c["title"], c["news_type"])
        district = detect_district(c["title"])
        highlight = extract_highlight_tag(c["title"], c["source_name"], c["news_type"])
        pub_dt = c["pub_dt"]
        if pub_dt.date() == now_hk.date():
            update_time = f"今日 {pub_dt.strftime('%H:%M')}"
        else:
            update_time = f"{pub_dt.month}月{pub_dt.day}日"

        hid = hashlib.md5(c["title"].encode("utf-8")).hexdigest()[:12]
        desc = (
            f"【{c['source_name']} 最新飲食快訊】{c['title']}。"
            f"（發佈日期：{pub_dt.strftime('%Y年%m月%d日')}｜點擊下方按鈕可前往原文查看完整優惠及分店詳情）"
        )
        full_details = [
            f"情報分類：{c['type_label']}",
            f"相關地區：{district}",
            f"新聞來源：{c['source_name']}（{pub_dt.strftime('%Y-%m-%d %H:%M')} HKT）",
            "此為系統每日自動彙整之香港飲食快訊，詳情請以商戶及原文報導為準。",
        ]
        articles.append(
            {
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
                "imageUrl": build_editorial_svg_data_uri(
                    c["news_type"], brand, district, c["title"], c["source_name"], update_time
                ),
                "sourceName": c["source_name"],
                "sourceUrl": c["link"],
                "publishedAt": int(pub_dt.timestamp() * 1000),
                "updatedAt": int(pub_dt.timestamp() * 1000),
                "_isAutoNews": True,
            }
        )

    stamp_str = now_hk.strftime("%Y-%m-%d %H:%M")
    js_content = (
        "// Pick For You (骰揀) 每日自動更新香港飲食情報快訊（GitHub Actions 全自動維護）\n"
        f"// 最後更新時間：{stamp_str} (香港時間) | 收錄：{len(articles)} 篇\n"
        f"window.PFY_AUTO_NEWS_UPDATED_AT = {json.dumps(stamp_str, ensure_ascii=False)};\n"
        f"window.PFY_AUTO_NEWS = {json.dumps(articles, ensure_ascii=False, separators=(',', ':'))};\n"
    )

    with open(OUT_JS_PATH, "w", encoding="utf-8") as f:
        f.write(js_content)

    counts = {k: sum(1 for a in articles if a["type"] == k) for k in ("new_item", "promo", "limited")}
    print(f"Generated {OUT_JS_PATH}: {len(articles)} articles ({counts}), size={len(js_content)//1024} KB")


if __name__ == "__main__":
    main()
