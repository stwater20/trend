"""每日挑戰的分享頁與預覽圖：d/YYYYMMDD/index.html + og.png。

LINE、Facebook 會依「網址」快取預覽圖，而且不看 # 後面的內容，
所以每天要有自己的網址，貼出去的圖才會跟著換。
圖片用 Chrome 對一段 HTML 截圖（GitHub Actions 的 ubuntu 映像檔已內建 Chrome），不需安裝套件。

手動重畫首頁用的 og.png 與 icon.png：python3 scripts/share_card.py
"""
import base64
import html
import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request
from datetime import date as Date

SITE_URL = "https://trend.sectools.tw/"
CARD_DIR = "d"
CHROMES = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
           "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]

INKS = {5: "#0a6b3c", 6: "#c4161c"}    # 日曆油墨：週六綠、週日紅，平日藍
BLUE = "#163c96"

STYLE = """
* { margin: 0; box-sizing: border-box; }
body { width: 1200px; height: 630px; overflow: hidden; font: 900 34px/1.3 Card; color: #1c1c22; background: #c4161c; padding: 34px 44px 0; }
.bar { height: 34px; margin: 0 -12px -14px; position: relative; z-index: 2; border-radius: 4px;
  background: repeating-linear-gradient(90deg, #ffd35c 0 20px, transparent 20px 34px) 0 16px / 100% 3px no-repeat, #9c0d13; box-shadow: 0 3px 5px rgba(40, 0, 0, .4); }
.page { height: 548px; background: #fffefa; display: grid; grid-template-columns: 372px 1fr; box-shadow: 0 5px 0 #ddd8cb, 0 7px 0 #9c0d13, 0 12px 0 #f3f1ea, 0 14px 0 #9c0d13; }
.date { margin: 42px 0 34px; padding: 0 30px; border-right: 4px solid var(--ink); color: var(--ink); text-align: center; white-space: nowrap; }
.date .m { font-size: 42px; border-bottom: 4px solid var(--ink); padding-bottom: 4px; }
.date .n { font: 400 262px/1 Slab, Card; letter-spacing: -.02em; margin: 14px -30px 0; }
.date .w { font-size: 54px; letter-spacing: .25em; margin-right: -.25em; }
.say { padding: 42px 44px 34px; display: flex; flex-direction: column; min-width: 0; }
.say h1 { font-size: 56px; line-height: 1.25; }
.say h1.home { font-size: 104px; line-height: 1.25; color: var(--ink); }
.say footer { margin-top: auto; display: flex; justify-content: space-between; font-size: 28px; white-space: nowrap; }
.say footer span:last-child { color: #c4161c; }
.vs { display: grid; grid-template-columns: 1fr 1fr; gap: 26px; margin-top: 30px; position: relative; }
.opt { height: 262px; color: #fff; display: grid; place-items: center; text-align: center; padding: 26px 40px 12px; line-height: 1.25; overflow: hidden; overflow-wrap: anywhere; box-shadow: inset 0 16px 0 rgba(0, 0, 0, .28), 0 6px 0 #ddd8cb; }
.vs i { position: absolute; left: 50%; top: 50%; translate: -50% -42%; width: 82px; height: 82px; border-radius: 50%; display: grid; place-items: center; font: 400 26px/1 Slab, Card; background: #ffd35c; color: #7c0a0f; }
"""


def esc(s):
    return html.escape(s, quote=True)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=30).read()


def font_css(text):
    """只下載圖上用到的字並內嵌；抓不到就丟例外，寧可沒圖也不要出現一堆方框。"""
    chars = "".join(sorted(set(text)))
    out = []
    for name, family in (("Card", "Noto+Serif+TC:wght@900"), ("Slab", "Alfa+Slab+One")):
        css = fetch(f"https://fonts.googleapis.com/css2?family={family}&text={urllib.parse.quote(chars)}").decode()
        for url in re.findall(r"url\((https://fonts\.gstatic\.com/[^)]+)\)", css):
            data = base64.b64encode(fetch(url)).decode()
            out.append(f"@font-face{{font-family:{name};src:url(data:font/ttf;base64,{data})}}")
    if not out:
        raise RuntimeError("no font in Google Fonts response")
    return "".join(out)


def screenshot(body, dest, size=(1200, 630)):
    chrome = next((p for p in map(shutil.which, CHROMES) if p), None)
    if not chrome:
        raise RuntimeError("Chrome not found")
    text = html.unescape(re.sub(r"<[^>]+>", "", body))
    page = f'<!doctype html><meta charset="utf-8"><style>{font_css(text)}{STYLE}</style><body>{body}'
    tmp = tempfile.mkdtemp()
    try:
        src, png = os.path.join(tmp, "card.html"), os.path.join(tmp, "card.png")
        with open(src, "w", encoding="utf-8") as f:
            f.write(page)
        subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                        "--force-device-scale-factor=1", f"--window-size={size[0]},{size[1]}", f"--user-data-dir={tmp}/profile",
                        f"--screenshot={png}", "file://" + src],
                       check=True, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        shutil.copyfile(png, dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def pick_question(qs):
    """挑最適合放在圖上的一題：關鍵字短、不含「A vs B」賽事（會跟題目的 VS 混淆）。"""
    return min(qs, key=lambda q: (" vs " in q[0] + q[2], len(q[0]) + len(q[2])))


def font_px(name):
    """依字寬決定字級，盡量兩行內放完（卡片內寬約 270px；英數字算半寬）。"""
    width = sum(1 if ord(c) > 0x2E80 else .6 for c in name)
    return 66 if width <= 4 else 52 if width <= 10 else 40


def page(num, month, week, ink, body):
    """一張撕日曆：左邊日期、右邊內容。"""
    return (f'<div class="bar"></div><div class="page" style="--ink:{ink}"><div class="date"><div class="m">{month}</div>'
            f'<div class="n">{num}</div><div class="w">{week}</div></div><div class="say">{body}</div></div>')


def daily_card(date, qs, dest):
    a, _, b, _ = pick_question(qs)
    day = Date.fromisoformat(date)
    opt = lambda s, bg: f'<div class="opt" style="background:{bg};font-size:{font_px(s)}px"><span>{esc(s)}</span></div>'
    screenshot(page(day.day, f"{day.month} 月", "星期" + "一二三四五六日"[day.weekday()], INKS.get(day.weekday(), BLUE),
                    f'<h1>哪個比較多人搜？</h1><div class="vs">{opt(a, "#c4161c")}{opt(b, BLUE)}<i>VS</i></div>'
                    f'<footer><span>每日挑戰 {len(qs)} 題</span><span>trend.sectools.tw</span></footer>'), dest)


def home_card(dest="og.png"):
    screenshot(page("?", "台灣熱搜", "每天看", BLUE, '<h1 class="home">今天台灣<br>在搜什麼？</h1>'
                    '<footer><span>熱搜、扭蛋、每日挑戰</span><span>trend.sectools.tw</span></footer>'), dest)


def icon(dest="icon.png"):
    screenshot('<style>body{width:512px;height:512px;padding:96px 106px}.pg{height:330px;background:#fffefa;color:#163c96;text-align:center;'
               'font:400 270px/300px Slab;padding-top:34px;box-shadow:0 8px 0 #ddd8cb,0 11px 0 #9c0d13,0 18px 0 #f3f1ea}'
               '.tp{height:56px;margin:0 -16px -22px;background:#ffd35c;position:relative}</style><div class="tp"></div><div class="pg">?</div>', dest, (512, 512))


def label(date):
    return f"{int(date[5:7])}/{int(date[8:])}"


def daily_page(date, qs):
    a, _, b, _ = pick_question(qs)
    slug = date.replace("-", "")
    url = f"{SITE_URL}{CARD_DIR}/{slug}/"
    title = esc(f"「{a}」和「{b}」，哪個比較多人搜？")
    desc = esc(f"{label(date)} 台灣熱搜每日挑戰：{len(qs)} 題，大家題目都一樣，看誰最懂台灣人在搜什麼。")
    return f"""<!doctype html>
<html lang="zh-Hant-TW">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<meta name="robots" content="noindex">
<meta property="og:type" content="website">
<meta property="og:url" content="{url}">
<meta property="og:site_name" content="台灣即時熱搜">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:image" content="{url}og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{url}og.png">
<script>location.replace("/" + (location.hash || "#c={slug}"));</script>
</head>
<body><a href="/#c={slug}">開始 {label(date)} 每日挑戰</a></body>
</html>
"""


def has_card(date):
    base = os.path.join(CARD_DIR, date.replace("-", ""))
    return all(os.path.exists(os.path.join(base, f)) for f in ("og.png", "index.html"))


def build(daily, dates):
    """替 dates 補上還沒有的分享頁，清掉題目已過期的，回傳目前有分享頁的日期。"""
    for date in dates:
        if not daily.get(date) or has_card(date):
            continue
        base = os.path.join(CARD_DIR, date.replace("-", ""))
        try:
            os.makedirs(base, exist_ok=True)
            daily_card(date, daily[date], os.path.join(base, "og.png"))
            with open(os.path.join(base, "index.html"), "w", encoding="utf-8") as f:
                f.write(daily_page(date, daily[date]))
        except Exception as e:  # 沒畫成就下次再試，戰帖會先用首頁網址，不影響熱搜更新
            print("share card failed:", date, repr(e))
    keep = {d.replace("-", "") for d in daily}
    for name in os.listdir(CARD_DIR) if os.path.isdir(CARD_DIR) else []:
        if re.fullmatch(r"\d{8}", name) and name not in keep:
            shutil.rmtree(os.path.join(CARD_DIR, name))
    return sorted((d for d in daily if has_card(d)), reverse=True)


if __name__ == "__main__":
    home_card()
    icon()
