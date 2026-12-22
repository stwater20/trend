"""每日挑戰的分享頁與預覽圖：d/YYYYMMDD/index.html + og.png。

LINE、Facebook 會依「網址」快取預覽圖，而且不看 # 後面的內容，
所以每天要有自己的網址，貼出去的圖才會跟著換。
圖片用 Chrome 對一段 HTML 截圖（GitHub Actions 的 ubuntu 映像檔已內建 Chrome），不需安裝套件。

手動重畫首頁用的 og.png：python3 scripts/share_card.py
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

SITE_URL = "https://trend.sectools.tw/"
CARD_DIR = "d"
CHROMES = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
           "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]

STYLE = """
* { margin: 0; box-sizing: border-box; }
body { width: 1200px; height: 630px; overflow: hidden; font-family: Card; font-weight: 900; color: #23253a; padding: 44px 60px;
  background: radial-gradient(#f0dcc6 2.4px, transparent 2.6px) 0 0 / 40px 40px #fff7ee; display: flex; flex-direction: column; }
header, footer { display: flex; align-items: center; gap: 20px; font-size: 34px; white-space: nowrap; }
.mark { width: 72px; height: 72px; border-radius: 20px; border: 5px solid #23253a; box-shadow: 5px 5px 0 #23253a; background: #ff5a36; display: grid; place-items: center; transform: rotate(-6deg); }
.mark svg { width: 46px; }
.tag { margin-left: auto; background: #ffc83d; border: 5px solid #23253a; border-radius: 16px; box-shadow: 5px 5px 0 #23253a; padding: 6px 24px; transform: rotate(2deg); }
h1 { font-size: 68px; line-height: 1.2; text-align: center; margin: auto 0; white-space: nowrap; }
h1.home { font-size: 124px; } h1 em { font-style: normal; color: #ff5a36; }
.vs { display: grid; grid-template-columns: 1fr 104px 1fr; gap: 24px; align-items: center; margin-bottom: auto; }
.opt { height: 216px; border: 6px solid #23253a; border-radius: 34px; box-shadow: 9px 9px 0 #23253a; color: #fff; display: grid; place-items: center; text-align: center; padding: 12px 22px; line-height: 1.2; overflow: hidden; word-break: break-word; }
.vs i { font-style: normal; font-size: 40px; width: 104px; height: 104px; display: grid; place-items: center; background: #ffc83d; border: 5px solid #23253a; border-radius: 26px; box-shadow: 5px 5px 0 #23253a; transform: rotate(-8deg); }
footer { justify-content: space-between; font-size: 32px; } footer span:last-child { color: #ff5a36; }
"""
MARK = ('<span class="mark"><svg viewBox="0 0 24 24"><path d="M12 2.5c.6 3.2 4.8 5.3 4.8 10.4a4.8 4.8 0 0 1-9.6 0c0-2.3 1.2-3.7 2.3-4.8'
        '.3 1.6 1 2.6 2 3 .1-3.5-.6-5.8.5-8.6z" fill="#fff" stroke="#23253a" stroke-width="1.6" stroke-linejoin="round"/>'
        '<path d="M12 13.2c1.4 1.3 2.2 2.3 2.2 3.6a2.2 2.2 0 0 1-4.4 0c0-1.3.8-2.3 2.2-3.6z" fill="#ffc83d"/></svg></span>')


def esc(s):
    return html.escape(s, quote=True)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=30).read()


def font_css(text):
    """只下載圖上用到的字並內嵌；抓不到就丟例外，寧可沒圖也不要出現一堆方框。"""
    chars = "".join(sorted(set(text)))
    css = fetch("https://fonts.googleapis.com/css2?family=Chiron+GoRound+TC:wght@900&text="
                + urllib.parse.quote(chars)).decode()
    out = []
    for url in re.findall(r"url\((https://fonts\.gstatic\.com/[^)]+)\)", css):
        out.append(f'@font-face{{font-family:Card;font-weight:900;src:url(data:font/ttf;base64,{base64.b64encode(fetch(url)).decode()})}}')
    if not out:
        raise RuntimeError("no font in Google Fonts response")
    return "".join(out)


def screenshot(body, dest):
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
                        "--force-device-scale-factor=1", "--window-size=1200,630", f"--user-data-dir={tmp}/profile",
                        f"--screenshot={png}", "file://" + src],
                       check=True, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        shutil.copyfile(png, dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def pick_question(qs):
    """挑最適合放在圖上的一題：關鍵字短、不含「A vs B」賽事（會跟題目的 VS 混淆）。"""
    return min(qs, key=lambda q: (" vs " in q[0] + q[2], len(q[0]) + len(q[2])))


def font_px(name):
    """依字寬決定字級，盡量兩行內放完（卡片內寬約 400px；英數字算半寬）。"""
    width = sum(1 if ord(c) > 0x2E80 else .6 for c in name)
    return 88 if width <= 4.4 else 64 if width <= 12 else 50


def daily_card(date, qs, dest):
    a, _, b, _ = pick_question(qs)
    opt = lambda s, bg: f'<div class="opt" style="background:{bg};font-size:{font_px(s)}px"><span>{esc(s)}</span></div>'
    screenshot(f'<header>{MARK}台灣即時熱搜<span class="tag">{label(date)} 每日挑戰</span></header>'
               f'<h1>哪個比較多人搜？</h1><div class="vs">{opt(a, "#ff6fa5")}<i>VS</i>{opt(b, "#4b8bff")}</div>'
               f'<footer><span>{len(qs)} 題，大家題目都一樣</span><span>trend.sectools.tw</span></footer>', dest)


def home_card(dest="og.png"):
    screenshot(f'<header>{MARK}台灣即時熱搜<span class="tag">每小時更新</span></header>'
               '<h1 class="home">今天台灣<br><em>在搜什麼？</em></h1>'
               '<footer><span>看熱搜、抽扭蛋、玩每日挑戰</span><span>trend.sectools.tw</span></footer>', dest)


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
