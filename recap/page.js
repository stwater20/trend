// 每日回顧頁共用：深淺色切換、分享按鈕
const root = document.documentElement;
const themeBtn = document.getElementById("theme");
const ICONS = {
  dark: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
  light: '<svg viewBox="0 0 24 24"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>',
};
const theme = () => root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
const paint = () => { themeBtn.innerHTML = ICONS[theme()]; };
paint();
themeBtn.addEventListener("click", () => {
  root.dataset.theme = theme() === "dark" ? "light" : "dark";
  try { localStorage.setItem("theme", root.dataset.theme); } catch (e) {}
  paint();
});

const shareBtn = document.getElementById("share");
shareBtn?.addEventListener("click", async () => {
  const url = document.querySelector('link[rel="canonical"]').href;
  if (navigator.share) return navigator.share({ title: document.title, url }).catch(() => {});
  try {
    await navigator.clipboard.writeText(url);
    shareBtn.textContent = "已複製連結";
  } catch (e) {
    prompt("複製這個連結", url);
  }
});

// 農曆：瀏覽器內建曆法換算，算不出來就留白
const lunarEl = document.getElementById("lunar");
if (lunarEl) {
  try {
    const CN = "一二三四五六七八九十";
    const fmt = new Intl.DateTimeFormat("zh-TW-u-ca-chinese", { month: "long", day: "numeric", timeZone: "Asia/Taipei" });
    const p = Object.fromEntries(fmt.formatToParts(new Date(lunarEl.dataset.date + "T12:00:00+08:00")).map(x => [x.type, x.value]));
    const d = parseInt(p.day, 10), m = p.month.replace("冬月", "十一月").replace(/[臘腊]月/, "十二月");
    const day = d <= 10 ? "初" + CN[d - 1] : d < 20 ? "十" + CN[d - 11] : d === 20 ? "二十" : d === 30 ? "三十" : "廿" + CN[d - 21];
    if (d) lunarEl.textContent = "農曆" + m + day;
  } catch (e) {}
}

// 撕下這頁：動畫跑完再換頁
const hang = document.getElementById("hang");
document.getElementById("tear")?.addEventListener("click", (e) => {
  if (e.metaKey || e.ctrlKey || e.shiftKey || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  e.preventDefault();
  const url = e.currentTarget.href;
  scrollTo({ top: 0, behavior: "smooth" });
  hang.classList.add("tearing");
  setTimeout(() => { location.href = url; }, 600);
});
addEventListener("pageshow", () => hang?.classList.remove("tearing"));
