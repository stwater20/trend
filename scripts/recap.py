"""每日熱搜回顧：recap/YYYY-MM-DD/index.html（每天一頁）與 recap/index.html（月曆）。

首頁只留 24 小時內的熱搜，這裡把每天的關鍵字、新聞永久留下來，讓搜尋引擎找得到。
資料存在 recap/data/YYYY-MM-DD.json，頁面每次都由資料重畫，內容沒變的檔案不會動到。
想拿掉某一則：從該日 JSON 刪除後重跑（兩天內的熱搜可能會再被寫回來）。

只重畫頁面、不抓資料：python3 scripts/recap.py
"""
import hashlib
import html
import json
import os
import re
import urllib.parse
from datetime import date as Date, datetime, timedelta, timezone

SITE_URL = "https://trend.sectools.tw/"
ROOT = "recap"
DATA_DIR = os.path.join(ROOT, "data")
WEEK = "一二三四五六日"
CATS = {"stock": "股市", "sports": "體育"}
FONT = "https://fonts.googleapis.com/css2?family=Alfa+Slab+One&amp;family=Noto+Sans+TC:wght@500;700&amp;family=Noto+Serif+TC:wght@900&amp;display=swap"
MARK = ('<svg viewBox="0 0 34 38" aria-hidden="true"><path d="M3 5h28v31H3z" fill="#fffefa"/><path d="M1 1h32v8H1z" fill="#ffd35c"/>'
        '<path d="M12.3 19.2a4.8 4.8 0 1 1 7.2 4.1c-1.8 1-2.5 1.9-2.5 3.6" fill="none" stroke="#163c96" stroke-width="3.6"/><path d="M15 29.4h4v3.8h-4z" fill="#163c96"/></svg>')
CN = "一二三四五六七八九十"


def esc(s):
    return html.escape(s or "", quote=True)


def volume(item):
    m = re.match(r"[\d,]+", item.get("traffic") or "")
    return int(m.group().replace(",", "")) if m else 0


def fmt(n):
    return f"{n // 10000} 萬+" if n >= 10000 else f"{n:,}+"


def md(day):
    return f"{int(day[5:7])}/{int(day[8:])}"


def weekday(day):
    return WEEK[Date.fromisoformat(day).weekday()]


def ink(day):
    """日曆油墨：週日紅、週六綠、平日藍。"""
    return {5: "sat", 6: "sun"}.get(Date.fromisoformat(day).weekday(), "wk")


def month_name(m):
    return ("十" + CN[m - 11] if m > 10 else CN[m - 1]) + "月"


def write(path, text):
    """內容相同就不寫，回傳有沒有變。"""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return True


def load():
    days = {}
    for name in sorted(os.listdir(DATA_DIR)) if os.path.isdir(DATA_DIR) else []:
        if re.fullmatch(r"\d{4}-\d\d-\d\d\.json", name):
            with open(os.path.join(DATA_DIR, name), encoding="utf-8") as f:
                days[name[:-5]] = json.load(f)
    return days


def record(days, items, now):
    """把熱搜依上榜日期併進各天的資料；搜尋量取看過的最大值。"""
    changed = set()
    for it in items:
        day = it["start"][:10]
        rec = days.setdefault(day, {"items": []})
        old = next((x for x in rec["items"] if x["kw"].lower() == it["kw"].lower()), None)
        new = {"kw": it["kw"], "label": it["label"], "traffic": it["traffic"],
               "start": it["start"], "cat": it.get("cat", ""), "news": it.get("news") or []}
        if it.get("ask"):
            new["ask"] = 1
        if old:
            new["traffic"] = max(old, new, key=volume)["traffic"]
            new["start"] = min(old["start"], new["start"])
            new["news"] = old["news"] or new["news"]
            if old["cat"] == "stock" and not new["cat"]:   # 這次股票名單沒抓到，別把「萬潤 6187」退回「6187」
                new["label"], new["cat"] = old["label"], old["cat"]
            if new == old:
                continue
            old.clear()
            old.update(new)
        else:
            rec["items"].append(new)
        changed.add(day)
    for day in changed:
        rec = days[day]
        rec["items"].sort(key=lambda x: (-volume(x), x["start"], x["kw"]))
        rec["updated"] = now.isoformat(timespec="minutes")
        write(os.path.join(DATA_DIR, day + ".json"), json.dumps(rec, ensure_ascii=False, indent=1) + "\n")


def headline_names(items, n):
    """標題與月曆用的關鍵字：依搜尋量取短的中文詞，略過整句提問與「氣象署／氣象局」這種幾乎一樣的。"""
    names = []
    for x in items:
        name = x["label"]
        if len(name) <= 16 and not x.get("ask") and re.search("[一-鿿]", name) and all(name[:4] != p[:4] for p in names):
            names.append(name)
    return (names or [x["label"][:16] for x in items])[:n]


def asset(name):
    with open(os.path.join(ROOT, name), "rb") as f:
        return f"/{ROOT}/{name}?v={hashlib.sha1(f.read()).hexdigest()[:8]}"


def layout(path, title, desc, ld, body, color="wk"):
    url = f"{SITE_URL}{path}"
    ld = json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="zh-Hant-TW" data-ink="{color}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{url}">
<link rel="icon" href="/icon.png?v=2">
<meta name="theme-color" content="#c4161c">
<meta property="og:type" content="article">
<meta property="og:url" content="{url}">
<meta property="og:site_name" content="台灣即時熱搜">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:image" content="{SITE_URL}og.png?v=3">
<meta property="og:locale" content="zh_TW">
<meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{FONT}">
<link rel="stylesheet" href="{asset('style.css')}">
<script>try {{ const t = localStorage.getItem("theme"); if (t) document.documentElement.dataset.theme = t; }} catch (e) {{}}</script>
<script type="application/ld+json">{ld}</script>
<script src="{asset('page.js')}" defer></script>
</head>
<body>
<header class="mast"><div class="wrap">
<a class="brand" href="/">{MARK}<b>台灣即時熱搜</b></a>
<nav><a href="/">現在熱搜</a><a href="/{ROOT}/">每日回顧</a></nav>
<button class="theme" id="theme" aria-label="切換深淺色"></button>
</div></header>
<main class="wrap">
{body}
</main>
<footer class="wrap">熱搜資料來自 <a href="https://trends.google.com.tw/trending?geo=TW" target="_blank" rel="noopener">Google 搜尋趨勢</a>。搜尋次數是 Google 提供的概略級距，新聞由 Google 比對，日期是關鍵字開始竄升的那天。</footer>
</body>
</html>
"""


def crumbs(*pairs):
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": SITE_URL + p} for i, (n, p) in enumerate(pairs)]}


def pager(prev, nxt):
    links = ([f'<a id="tear" href="/{ROOT}/{prev}/" rel="prev">撕下這頁，看 {md(prev)}</a>'] if prev else [])
    links += [f'<a href="/{ROOT}/{nxt}/" rel="next">看後一天 {md(nxt)}</a>'] if nxt else ['<a href="/">看今天的熱搜</a>']
    return f'<nav class="pager" aria-label="前後一天">{"".join(links)}</nav>'


def entry(x, seen, big):
    q = urllib.parse.quote(x["label"])
    tags = f'<span class="tag">{CATS[x["cat"]]}</span>' if x.get("cat") in CATS else ""
    tags += '<span class="tag">整句提問</span>' if x.get("ask") else ""
    news = list({n["t"]: n for n in x["news"] if re.match(r"https?://", n["u"])}.values())[:3 if big else 1]
    lis = "".join(f'<li><a href="{esc(n["u"])}" target="_blank" rel="noopener">{esc(n["t"])}</a> <small>{esc(n["s"])}</small></li>'
                  for n in news)
    again = ""
    if seen:
        again = ('<p class="again">之前也上過榜：'
                 + "、".join(f'<a href="/{ROOT}/{d}/">{md(d)}</a>' for d in seen[-3:]) + "</p>")
    return (f'<li class="kw"><h3><a href="https://www.google.com/search?q={q}" target="_blank" rel="noopener">{esc(x["label"])}</a>{tags}'
            f'<time datetime="{x["start"]}">{x["start"][11:16]}</time></h3>'
            + (f'<ul class="news">{lis}</ul>' if lis else "") + again + "</li>")


def day_page(day, items, seen, prev, nxt):
    y, m, d = (int(s) for s in day.split("-"))
    top = headline_names(items, 3)
    peak = volume(items[0])
    first = [x for x in items if volume(x) == peak]
    times = (fmt(peak)[:-1] + " 次").replace("萬 次", "萬次")
    if len(first) == 1:
        lead = f'最多人搜的是「{first[0]["label"]}」，超過 {times}。'
    else:
        names = headline_names(first, 4)
        lead = f'最熱的 {len(first)} 個都超過 {times}{"，包括" if len(names) < len(first) else "："}{"、".join(names)}。'
    lead = f"這天有 {len(items)} 個關鍵字上榜。{lead}"

    tiers = []
    for v in sorted({volume(x) for x in items}, reverse=True):
        group = [x for x in items if volume(x) == v]
        big = v >= 1000 or v == peak
        tiers.append(f'<section class="tier{" big" if big else ""}"><h2><b>{fmt(v)}</b><span>次搜尋</span></h2><ul>'
                     + "".join(entry(x, seen.get(x["kw"].lower(), []), big) for x in group) + "</ul></section>")

    path = f"{ROOT}/{day}/"
    title = f"{m}/{d} 台灣熱搜回顧：{'、'.join(top)}（{y} 年）"
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "ItemList", "name": f"{y} 年 {m} 月 {d} 日台灣熱搜", "numberOfItems": len(items), "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": x["label"]} for i, x in enumerate(items)]},
        crumbs(("台灣即時熱搜", ""), ("每日回顧", f"{ROOT}/"), (f"{m}/{d}", path))]}
    under = f'<div class="under sheet" data-ink="{ink(prev)}" aria-hidden="true"><b>{int(prev[8:])}</b></div>' if prev else ""
    body = f"""<div class="hang" id="hang">
{under}
<article class="page sheet">
<div class="top">
<div class="date">
<div class="ym"><span>{y}</span><b>{month_name(m)}</b><span>民國 {y - 1911} 年</span></div>
<div class="num">{d}</div>
<div class="wk">星期{weekday(day)}</div>
<div class="lunar" id="lunar" data-date="{day}"></div>
</div>
<div class="say">
<h1>{md(day)} 台灣在搜什麼？</h1>
<p>{esc(lead)}</p>
<div class="btns"><a class="btn primary" href="/#game">玩今天的每日挑戰</a><button class="btn" id="share">分享這一天</button><a class="btn" href="/{ROOT}/">看月曆</a></div>
</div>
</div>
{"".join(tiers)}
{pager(prev, nxt)}
</article>
</div>"""
    return layout(path, title, f"{y} 年 {m} 月 {d} 日台灣 Google 熱搜回顧。{lead}附當天相關新聞。", ld, body, ink(day))


def index_page(pages):
    months = {}
    for day in pages:
        months.setdefault(day[:7], []).append(day)
    out = []
    for month in sorted(months, reverse=True):
        cells = []
        for i, day in enumerate(sorted(months[month])):
            names = headline_names(pages[day]["items"], 3)
            col = f' style="--col:{Date.fromisoformat(day).weekday() + 1}"'
            cells.append(f'<li{col} data-ink="{ink(day)}"><a href="/{ROOT}/{day}/"><b>{int(day[8:])}</b><i>{weekday(day)}</i>'
                         f'<span>{"".join(f"<span>{esc(n)}</span>" for n in names)}</span></a></li>')
        head = "".join(f'<span data-ink="{c}">{w}</span>' for w, c in zip(WEEK, ["wk"] * 5 + ["sat", "sun"]))
        y, m = int(month[:4]), int(month[5:])
        out.append(f'<div class="hang"><section class="month page sheet"><h2>{month_name(m)}<span>{y} 年 {m} 月</span></h2>'
                   f'<div class="wk7" aria-hidden="true">{head}</div><ol>{"".join(cells)}</ol></section></div>')
    path = f"{ROOT}/"
    first = min(pages)
    desc = f"台灣每天的 Google 熱搜都留在這裡，從 {first[:4]} 年 {int(first[5:7])} 月 {int(first[8:])} 日開始。點日期看當天大家在搜什麼、相關新聞是哪幾則。"
    body = (f'<div class="lead"><h1>那天台灣在搜什麼？</h1><p>{desc}</p></div>' + "".join(out))
    ld = {"@context": "https://schema.org", "@graph": [crumbs(("台灣即時熱搜", ""), ("每日回顧", path))]}
    return layout(path, "台灣熱搜回顧：每天大家在搜什麼", desc, ld, body)


def build(days, today):
    """畫出 today 之前每一天的頁面（今天還沒過完，看首頁就好），回傳 sitemap 要列的 [(路徑, 更新時間)]。"""
    pages = {d: days[d] for d in sorted(days) if d < today and days[d]["items"]}
    if not pages:
        return []
    order, seen = list(pages), {}
    for i, day in enumerate(order):
        items = pages[day]["items"]
        write(os.path.join(ROOT, day, "index.html"),
              day_page(day, items, seen, order[i - 1] if i else None, order[i + 1] if i + 1 < len(order) else None))
        for x in items:                             # 只往回找，舊頁面不會因為新的一天而一直變動
            seen.setdefault(x["kw"].lower(), []).append(day)
    write(os.path.join(ROOT, "index.html"), index_page(pages))
    latest = max(p["updated"] for p in pages.values())
    return [(f"{ROOT}/", latest)] + [(f"{ROOT}/{d}/", pages[d]["updated"]) for d in reversed(order)]


if __name__ == "__main__":
    build(load(), f"{datetime.now(timezone(timedelta(hours=8))):%Y-%m-%d}")
