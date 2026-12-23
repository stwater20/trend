#!/usr/bin/env python3
"""抓取 Google Trends 台灣熱搜 RSS，輸出 trends.json / history.json，
並把最新熱搜預先寫進 index.html（SEO 與首屏秒開）、每日回顧頁與 sitemap.xml。"""
import html
import json
import random
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import recap
import share_card

RSS_URL = "https://trends.google.com/trending/rss?geo=TW"
SITE_URL = "https://trend.sectools.tw/"
NS = {"ht": "https://trends.google.com/trending/rss"}
TW_TZ = timezone(timedelta(hours=8))
POOL_HOURS = 24      # 熱搜池保留時間：RSS 一次只給約 10 筆，累積 24 小時內的關鍵字
MAX_ITEMS = 30
HISTORY_DAYS = 7
DAILY_ROUNDS = 5     # 每日挑戰題數（index.html 的戰帖連結也用這個長度）
DAILY_FREEZE_HOUR = 18  # 幾點後就把明天的題目定案並畫好預覽圖（午夜後不一定馬上有排程執行）
DAILY_KEEP = 7       # 每日挑戰題目保留天數，讓幾天前的戰帖連結還能玩


NEWS_RSS = "https://news.google.com/rss/search?q={q}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
STOCK_APIS = [  # 上市、上櫃股票代號 → 名稱，用來把「1519」變成「華城」
    ("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL", "Code", "Name"),
    ("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes", "SecuritiesCompanyCode", "CompanyName"),
]
NEWS_FILL_MAX = 15   # 每次最多替幾個沒有新聞的關鍵字補抓 Google 新聞

CJK = r"[㐀-鿿豈-﫿　-〿＀-￯]"
AI_PREFIX = re.compile(r"^(請(你)?(幫我)?(告訴我|說明|介紹|整理)|告訴我|請問|幫我(整理|查))\s*")
AI_SUFFIX = re.compile(r"(的|之)?(最新)?(相關)?(消息|新聞與說明|新聞|動態|市況|資訊|說明|情況|進度)$")


def traffic_num(s):
    m = re.match(r"([\d,]+)", s or "")
    return int(m.group(1).replace(",", "")) if m else 0


def get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=timeout).read()


def clean_kw(kw):
    """Google 熱搜常出現「肯德基 紙 包 雞」這種被斷開的詞，以及 AI 模式的整句提問，整理成好讀的標題。"""
    s = " ".join((kw or "").split())
    s = re.sub(r"\s+對\s+", " vs ", s)                         # 「火箭 對 公鹿」→「火箭 vs 公鹿」
    s = re.sub(rf"(?<={CJK}) (?={CJK})", "", s)                 # 中文字之間的空白
    s = AI_PREFIX.sub("", s)
    s = s.rstrip("。.?？!！ ")
    for _ in range(2):
        s2 = AI_SUFFIX.sub("", s).rstrip("，, ")
        if len(s2) < 4:
            break
        s = s2
    return s or kw


def is_prompt(kw):
    """看起來像整句提問（而不是關鍵字）。"""
    return bool(AI_PREFIX.match(kw)) or len(kw) > 22


def load_stocks():
    names = {}
    for url, kcode, kname in STOCK_APIS:
        try:
            for row in json.loads(get(url, 30)):
                code, name = (row.get(kcode) or "").strip(), (row.get(kname) or "").strip()
                if code and name:
                    names[code] = name
        except Exception as e:  # 抓不到就算了，不影響主流程
            print("stock list failed:", url, e)
    return names


def categorize(label, stocks):
    if label in stocks or label in set(stocks.values()):
        return "stock"
    if re.search(r" vs |ＶＳ", label, re.I) or re.search(r"(nba|mlb|英超|西甲|中職|世界盃|聯盃)", label, re.I):
        return "sports"
    return ""


def enrich(it, stocks):
    """補上顯示用標題 label、分類 cat，股票代號換成公司名稱。"""
    kw = it["kw"]
    label = clean_kw(kw)
    code = label.replace(" ", "")
    year = int(it.get("start", "0")[:4])
    is_year = code in (str(year), str(year + 1))    # 「2027」多半是在搜年份，不是大成鋼
    if re.fullmatch(r"\d{4,6}[A-Z]?", code) and code in stocks and not is_year:
        label = f"{stocks[code]} {code}"
        it["cat"] = "stock"
    else:
        it["cat"] = "" if is_year else categorize(label, stocks)
    if is_prompt(kw) and it.get("news"):
        label = it["news"][0]["t"]          # 整句提問 → 改用新聞標題當顯示名稱
        it["ask"] = 1
    elif is_prompt(kw):
        it["ask"] = 1
    else:
        it.pop("ask", None)
    it["label"] = label
    it["q"] = label if it.get("ask") and it.get("news") else clean_kw(kw)
    return it


def fetch_news(query):
    root = ET.fromstring(get(NEWS_RSS.format(q=urllib.parse.quote(query + " when:2d"))))
    out = []
    for n in list(root.iter("item"))[:3]:
        src = (n.findtext("source") or "").strip()
        t = html.unescape((n.findtext("title") or "").strip())
        if src and t.endswith(" - " + src):
            t = t[: -len(src) - 3]
        u = (n.findtext("link") or "").strip()
        if t and u:
            out.append({"t": t, "u": u, "s": src})
    return out


def fill_news(items, now):
    """熱搜 RSS 沒附新聞的關鍵字，改從 Google 新聞搜尋補 3 則，每 6 小時最多重試一次。"""
    n = 0
    for it in items:
        if it.get("news") or n >= NEWS_FILL_MAX:
            continue
        tried = it.get("nt")
        if tried and now - datetime.fromisoformat(tried) < timedelta(hours=6):
            continue
        if n:
            time.sleep(2)                           # Google 新聞會擋太密集的請求
        n += 1
        it["nt"] = now.isoformat(timespec="minutes")
        try:
            it["news"] = fetch_news(it.get("q") or it["kw"])
        except Exception as e:
            print("news failed:", it["kw"], e)


def fetch_rss(now):
    root = ET.fromstring(get(RSS_URL, 30))
    items = []
    for it in root.iter("item"):
        kw = " ".join((it.findtext("title") or "").split())
        if not kw:
            continue
        try:
            start = parsedate_to_datetime(it.findtext("pubDate")).astimezone(TW_TZ)
        except (TypeError, ValueError):
            start = now
        news = []
        for n in it.findall("ht:news_item", NS):
            t = n.findtext("ht:news_item_title", default="", namespaces=NS).strip()
            u = n.findtext("ht:news_item_url", default="", namespaces=NS).strip()
            s = n.findtext("ht:news_item_source", default="", namespaces=NS).strip()
            if t and u:
                news.append({"t": html.unescape(t), "u": u, "s": s})
        items.append({
            "kw": kw,
            "traffic": it.findtext("ht:approx_traffic", default="", namespaces=NS),
            "start": start.isoformat(timespec="minutes"),
            "pic": it.findtext("ht:picture", default="", namespaces=NS),
            "news": news[:3],
        })
    return items


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def merge_pool(fresh, prev, now):
    """新抓到的關鍵字與前次資料合併，保留 POOL_HOURS 內出現過的熱搜。"""
    prev_updated = prev.get("updated_iso")
    if not prev_updated and prev.get("updated"):            # 舊格式只有 "YYYY-MM-DD HH:MM"
        prev_updated = prev["updated"].replace(" ", "T") + "+08:00"
    prev_updated = prev_updated or now.isoformat(timespec="minutes")
    pool = {}
    for it in prev.get("items", []):
        it = dict(it)
        it.setdefault("start", prev_updated)          # 舊格式沒有 start
        if isinstance(it.get("news"), dict):           # 舊格式 news 是單一物件
            it["news"] = [it["news"]]
        it["news"] = it.get("news") or []
        pool[it["kw"].lower()] = it
    for it in fresh:
        old = pool.get(it["kw"].lower())
        if old:
            if traffic_num(old.get("traffic")) > traffic_num(it["traffic"]):
                it["traffic"] = old["traffic"]
            it["start"] = min(it["start"], old["start"])
            it["news"] = it["news"] or old["news"]
            it["pic"] = it["pic"] or old.get("pic", "")
            if old.get("nt"):
                it["nt"] = old["nt"]
        pool[it["kw"].lower()] = it
    cutoff = now - timedelta(hours=POOL_HOURS)
    items = [it for it in pool.values()
             if datetime.fromisoformat(it["start"]) >= cutoff]
    items.sort(key=lambda it: (traffic_num(it["traffic"]), it["start"]), reverse=True)
    return items[:MAX_ITEMS]


def update_history(history, items, stocks):
    days = history.get("days", {})
    for d, lst in days.items():                      # 舊資料也套用新的標題整理
        for x in lst:
            x.setdefault("label", enrich(dict(x), stocks)["label"])
    for it in items:
        day = it["start"][:10]
        lst = {x["kw"].lower(): x for x in days.get(day, [])}
        old = lst.get(it["kw"].lower())
        if not old or traffic_num(it["traffic"]) > traffic_num(old["traffic"]):
            lst[it["kw"].lower()] = {"kw": it["kw"], "label": it["label"], "traffic": it["traffic"]}
        days[day] = sorted(lst.values(), key=lambda x: traffic_num(x["traffic"]), reverse=True)[:20]
    keep = sorted(days, reverse=True)[:HISTORY_DAYS]
    return {"days": {d: days[d] for d in sorted(keep, reverse=True)}}


def daily_pool(days, before):
    """每日挑戰的候選關鍵字：由新到舊取 before 之前的熱搜，直到夠出題。"""
    pool = []
    for d in sorted((d for d in days if d < before), reverse=True):
        for x in days[d]:
            name = x.get("label") or x["kw"]
            # 只留短的中文關鍵字：整句新聞標題太長，外語熱搜對多數人沒有猜的樂趣
            if not traffic_num(x["traffic"]) or len(name) > 16 or not re.search(CJK, name):
                continue
            # 「交通部中央氣象署／氣象局」「曼聯／兵工廠 vs 曼聯」這種太像的只留一個
            if any(name in p[0] or p[0] in name or name[:4] == p[0][:4] for p in pool):
                continue
            pool.append((name, x["traffic"]))
        if len(pool) >= DAILY_ROUNDS * 2 + 2:
            break
    return pool


def make_daily(days, date):
    """用 date 前一天的熱搜出題：每題兩個搜尋量不同的關鍵字，由簡單（差距大）到難。"""
    pool = daily_pool(days, date)
    rng = random.Random(date)
    for _ in range(500):
        if len(pool) < DAILY_ROUNDS * 2:
            break
        chosen = rng.sample(pool, DAILY_ROUNDS * 2)
        pairs = list(zip(chosen[::2], chosen[1::2]))
        if all(traffic_num(a[1]) != traffic_num(b[1]) for a, b in pairs):
            def gap(pair):
                lo, hi = sorted(traffic_num(x[1]) for x in pair)
                return hi / lo
            pairs.sort(key=gap, reverse=True)
            return [[a[0], a[1], b[0], b[1]] for a, b in pairs]
    return None


def update_daily(daily, days, now):
    """今天的題目一旦出現就不再更動（大家才會玩到同一份）；明天的每次重出，畫好預覽圖或過了午夜就定案。"""
    today, tomorrow = (f"{now + timedelta(days=n):%Y-%m-%d}" for n in (0, 1))
    daily = dict(daily)
    for date in (today, tomorrow):
        if daily.get(date) and (date == today or share_card.has_card(date)):
            continue
        qs = make_daily(days, date)
        if qs:
            daily[date] = qs
    return {d: daily[d] for d in sorted(daily, reverse=True)[:DAILY_KEEP + 1]}


def esc(s):
    return html.escape(s or "", quote=True)


def for_recap(items):
    """回顧頁保留原本的提問（新聞標題會列在底下，不必重複）。"""
    return [dict(it, label=clean_kw(it["kw"])) if it.get("ask") else it for it in items]


def prerender(data, now):
    """把熱搜寫進 index.html 的標記區塊，讓搜尋引擎與無 JS 環境也看得到內容。"""
    with open("index.html", encoding="utf-8") as f:
        page = f.read()
    items = data["items"]
    top = [it["label"] for it in items[:3]]
    date_label = f"{now.month}/{now.day}"

    title = f"台灣即時熱搜排行榜 {date_label}｜{'、'.join(top)}… 今天大家在搜什麼"
    desc = (f"{now.month} 月 {now.day} 日台灣 Google 熱搜：" + "、".join(it["label"] for it in items[:6])
            + "。每小時自動更新，點關鍵字立刻看相關新聞與討論。")
    page = re.sub(r"<title>.*?</title>", f"<title>{esc(title)}</title>", page, flags=re.S)
    page = re.sub(r'(<meta name="description" content=")[^"]*(")', rf"\g<1>{esc(desc)}\g<2>", page)
    page = re.sub(r'(<meta property="og:description" content=")[^"]*(")', rf"\g<1>{esc(desc)}\g<2>", page)

    lis = []
    for i, it in enumerate(items):
        head = it["news"][0]["t"] if it["news"] else ""
        lis.append(f'<li><b>{i + 1}. {esc(it["label"])}</b> {esc(it["traffic"])} 次搜尋'
                   + (f' — {esc(head)}' if head else "") + "</li>")
    static = "<ol class=\"seo-list\">" + "".join(lis) + "</ol>"
    page = re.sub(r"<!--TRENDS-->.*?<!--/TRENDS-->", lambda _: f"<!--TRENDS-->{static}<!--/TRENDS-->", page, flags=re.S)

    ld = {
        "@context": "https://schema.org", "@type": "ItemList",
        "name": f"台灣 Google 熱搜關鍵字 {now:%Y-%m-%d}",
        "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": it["label"]}
                            for i, it in enumerate(items[:20])],
    }
    page = re.sub(r'(<script type="application/ld\+json" id="ld-list">).*?(</script>)',
                  lambda m: m.group(1) + json.dumps(ld, ensure_ascii=False) + m.group(2), page, flags=re.S)
    # 內嵌資料：首屏不必等 fetch
    embedded = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    page = re.sub(r'(<script type="application/json" id="data">).*?(</script>)',
                  lambda m: m.group(1) + embedded + m.group(2), page, flags=re.S)
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(page)


def write_sitemap(now, recap_urls):
    urls = "".join(f"  <url><loc>{SITE_URL}{path}</loc><lastmod>{mod}</lastmod></url>\n" for path, mod in recap_urls)
    with open("sitemap.xml", "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                f"  <url><loc>{SITE_URL}</loc><lastmod>{now.isoformat(timespec='seconds')}</lastmod>"
                "<changefreq>hourly</changefreq><priority>1.0</priority></url>\n"
                f"{urls}</urlset>\n")


def main():
    now = datetime.now(TW_TZ)
    fresh = fetch_rss(now)
    if not fresh:
        raise SystemExit("No items parsed; keep previous trends.json")

    prev = load_json("trends.json", {})
    items = merge_pool(fresh, prev, now)
    stocks = load_stocks()
    for it in items:
        enrich(it, stocks)
    fill_news(items, now)
    for it in items:
        enrich(it, stocks)                          # 補到新聞後，整句提問改用新聞標題
    history = update_history(load_json("history.json", {}), items, stocks)
    daily = update_daily(prev.get("daily", {}), history["days"], now)
    card_days = [now] + ([now + timedelta(days=1)] if now.hour >= DAILY_FREEZE_HOUR else [])
    data = {
        "updated": now.strftime("%Y-%m-%d %H:%M"),
        "updated_iso": now.isoformat(timespec="minutes"),
        "items": items,
        "history": history["days"],
        "daily": daily,
        "cards": share_card.build(daily, [f"{d:%Y-%m-%d}" for d in card_days]),
    }
    with open("trends.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    with open("history.json", "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=1)
    prerender(data, now)
    days = recap.load()
    recap.record(days, for_recap(items), now)
    write_sitemap(now, recap.build(days, f"{now:%Y-%m-%d}"))
    print("Wrote", len(items), "items")


if __name__ == "__main__":
    main()
