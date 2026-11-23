"""HTML of the personal page /me/<link> and of the block added to the subscription page.

subwrap.py collects the data; here is only markup. Everything that comes from the panel (name, device models)
goes in as JSON and is shown through textContent, never as HTML.
"""
import html
import json

FONTS = '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600&family=Unbounded:wght@600;700&display=swap">'

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#151922;color:#e6e9ef;font:16px/1.55 Montserrat,sans-serif}
main{max-width:860px;margin:0 auto;padding:28px 20px 100px}
h1{font:700 28px/1.2 Unbounded,sans-serif;margin:0 0 10px;letter-spacing:-.02em} h2{font:700 19px/1.2 Unbounded,sans-serif;margin:0 0 14px;letter-spacing:-.02em}
p{margin:0 0 8px} .quiet{color:#9aa3ad} .small{font-size:14px}
a{color:#5fe0ee;text-decoration:none;border-bottom:1px solid rgba(95,224,238,.35)} a:hover,a:focus-visible{border-color:#5fe0ee;outline:none}
.top{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:22px} .back{border:1px solid #3a414e;border-radius:12px;padding:9px 14px;color:#cfd5df;font-size:15px;white-space:nowrap} .back:hover,.back:focus-visible{border-color:#2fb8c8;color:#5fe0ee} .brand{display:inline-flex;align-items:center;gap:14px;border:0;color:#e6e9ef;font:700 17px/1 Unbounded,sans-serif;letter-spacing:-.01em} .brand img{width:28px;height:36px} .brand:hover,.brand:focus-visible{color:#5fe0ee;border:0}
section{background:#1c212b;border:1px solid #2a303b;border-radius:22px;padding:24px 28px 26px;margin-top:18px}
.hint{background:#2a2414;color:#ffe2a0;padding:14px 18px;margin-top:18px;border-radius:14px} .hint b{font-weight:600;color:#ffd77a}
.big{font-size:26px;font-weight:600;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.facts{display:flex;gap:36px;flex-wrap:wrap;margin:2px 0 18px} .facts div span{display:block;color:#9aa3ad;font-size:14px}
.chart{position:relative;height:150px;display:flex;align-items:flex-end;gap:2px;padding-bottom:22px}
.chart .b{flex:1;position:relative;height:100%;display:flex;align-items:flex-end}
.chart .b i{display:block;width:100%;background:#26a3b2;border-radius:4px 4px 0 0;min-height:2px}
.chart .b.fut i{background:#262b33}
.chart .b:hover i,.chart .b:focus i{background:#5fe0ee} .chart .b:focus{outline:none}
.chart .b em{position:absolute;bottom:-20px;left:50%;transform:translateX(-50%);font-style:normal;font-size:11px;color:#9aa3ad}
.chart .axis{position:absolute;left:0;right:0;bottom:22px;border-top:1px solid #2c323b}
.tt{position:absolute;z-index:10;pointer-events:none;background:#262b33;padding:6px 10px;font-size:14px;white-space:nowrap;transform:translate(-50%,-110%);display:none}
.tt b{font-weight:600}
table.months{border-spacing:0 5px;width:100%;max-width:520px;margin-top:6px}
table.months th{font-weight:400;text-align:left;width:92px;padding-right:10px}
table.months td.bar{background:#262b33;height:16px;padding:0;border-radius:4px;overflow:hidden} table.months td.bar i{display:block;height:16px;background:#26a3b2}
table.months td.v{width:82px;text-align:right;color:#9aa3ad;font-variant-numeric:tabular-nums;padding-left:10px}
.dev{display:grid;grid-template-columns:1fr auto;gap:2px 16px;padding:12px 0;border-top:1px solid #232831} .dev:first-of-type{border-top:0}
.dev .when{text-align:right;color:#9aa3ad;font-size:14px;font-variant-numeric:tabular-nums} .dev .sub{color:#9aa3ad;font-size:14px}
.dev.old .name{color:#9aa3ad} .tag{font-size:13px;padding:1px 8px;border-radius:6px;margin-left:8px;background:#4a3a12;color:#ffd77a;white-space:nowrap}
.meter{display:flex;gap:3px;margin:4px 0 14px;flex-wrap:wrap}.meter i{width:22px;height:8px;background:#262b33;border-radius:3px}.meter i.on{background:#26a3b2}
.sq{display:inline-block;width:18px;height:18px} .sq.ok{background:#35b37a} .sq.mid{background:#e0a92e} .sq.bad{background:#e05252} .sq.na{background:#262b33}
table.days{border-spacing:3px;font-variant-numeric:tabular-nums} table.days th{font-weight:400;font-size:12px;color:#9aa3ad;text-align:center;padding:0}
table.days th.e{text-align:left;color:#e4e7eb;font-size:14px;padding-right:10px;white-space:nowrap} table.days td{padding:0}
.legend{font-size:13px;color:#9aa3ad;margin-top:8px} .legend .sq{width:11px;height:11px;margin:0 4px 0 12px;vertical-align:-1px} .legend .sq:first-child{margin-left:0}
.btn{display:inline-block;margin-top:6px;padding:11px 20px;border-radius:12px;background:#2fb8c8;color:#0d1e22;font-weight:600;border:0}
.btn:hover,.btn:focus-visible{background:#5fe0ee;outline:none}
@media (max-width:640px){
  main{padding:18px 12px 70px} h1{font-size:25px} section{padding:16px 14px 18px}
  .top{flex-wrap:wrap} .brand{font-size:14px;gap:10px} .brand img{width:22px;height:29px} .back{font-size:14px;padding:7px 10px}
  .facts{gap:22px} .big{font-size:22px} .chart{height:120px;gap:1px}
  .sq{width:14px;height:14px} table.days{border-spacing:2px}
}
"""

BODY = """<main>
<header>
  <div class="top"><a class="brand" id="home"><img src="/logo.svg" alt=""><span id="brand"></span></a><a class="back" id="back">← На главную</a></div>
  <h1 id="name"></h1>
  <p class="quiet small" id="meta"></p>
</header>
<div class="hint" id="hint" hidden><b id="hint-b"></b> <span id="hint-t"></span></div>
<section><h2>Подключить ещё одно устройство</h2><a class="btn" id="setup">Перейти к установке</a></section>
<section>
  <h2>Трафик</h2>
  <div class="facts">
    <div><span id="mlabel"></span><b class="big" id="mval"></b></div>
    <div><span>за всё время</span><b class="big" id="life"></b></div>
    <div><span>с первого подключения</span><b class="big" id="days"></b></div>
  </div>
  <div class="chart" id="chart"><div class="axis"></div><div class="tt" id="tt"></div></div>
  <table class="months" id="months"></table>
</section>
<section>
  <h2>Устройства</h2>
  <p><b id="devcount"></b> <span class="quiet" id="devlimit"></span></p>
  <div class="meter" id="meter"></div>
  <div id="devices"></div>
</section>
<section id="ent-sec">
  <h2 id="ent-title"></h2>
  <p class="quiet small" id="ent-note"></p>
  <div id="entrances"></div>
  <div class="legend"><span class="sq ok"></span>работал<span class="sq mid"></span>работал с перебоями<span class="sq bad"></span>не работал<span class="sq na"></span>нет данных</div>
</section>
</main>"""

JS = r"""
const el = (t, cls, txt) => { const e = document.createElement(t); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
const $ = id => document.getElementById(id);
const gb = v => v < 1 ? Math.max(Math.round(v * 1024), v > 0 ? 1 : 0) + " МБ" : (v >= 10 ? Math.round(v) : v.toFixed(1).replace(".", ",").replace(",0", "")) + " ГБ";
$("home").href = D.setup; $("back").href = D.setup; $("setup").href = D.setup;
$("brand").textContent = D.title; $("name").textContent = D.name; $("meta").textContent = D.meta;
if (D.hint) { $("hint").hidden = false; $("hint-b").textContent = D.hint[0]; $("hint-t").textContent = D.hint[1]; }
$("mlabel").textContent = "в " + D.month_in; $("mval").textContent = D.month; $("life").textContent = D.life; $("days").textContent = D.days;
const chart = $("chart"), tt = $("tt"), max = Math.max(0.01, ...D.daily.filter(v => v != null));
D.daily.forEach((v, k) => { const d = k + 1, b = el("div", "b" + (v == null ? " fut" : ""));
  const i = el("i"); i.style.height = v == null ? "2px" : Math.max(v / max * 100, 1.5) + "%"; b.appendChild(i);
  if (d === 1 || d % 5 === 0) b.appendChild(el("em", null, d));
  if (v != null) { b.tabIndex = 0;
    const show = () => { tt.textContent = ""; tt.append(el("b", null, gb(v)), ` ${d} ${D.month_of}`); tt.style.display = "block";
      tt.style.left = (b.offsetLeft + b.offsetWidth / 2) + "px"; tt.style.top = (b.offsetHeight - b.firstChild.offsetHeight - 22) + "px"; };
    b.addEventListener("pointerenter", show); b.addEventListener("focus", show);
    b.addEventListener("pointerleave", () => tt.style.display = "none"); b.addEventListener("blur", () => tt.style.display = "none"); }
  chart.appendChild(b); });
const mt = $("months"), mm = Math.max(0.01, ...D.months.map(x => x[1]));
D.months.forEach(([m, v]) => { const tr = el("tr"); tr.appendChild(el("th", null, m));
  const td = el("td", "bar"), i = el("i"); i.style.width = (v / mm * 100) + "%"; td.appendChild(i); tr.appendChild(td);
  tr.appendChild(el("td", "v", gb(v))); mt.appendChild(tr); });
$("devcount").textContent = D.devices.length;
if (D.limit) { $("devlimit").textContent = "из " + D.limit + " возможных";
  for (let k = 0; k < D.limit; k++) $("meter").appendChild(el("i", k < D.devices.length ? "on" : "")); }
D.devices.forEach(x => { const r = el("div", "dev" + (x.old ? " old" : "")), n = el("div", "name", x.name);
  if (x.tag) n.appendChild(el("span", "tag", x.tag)); r.append(n, el("div", "when", x.when), el("div", "sub", x.sub)); $("devices").appendChild(r); });
if (!D.ent) { $("ent-sec").hidden = true; } else {
  $("ent-title").textContent = D.ent.title || "Как работал VPN за неделю"; $("ent-note").textContent = D.ent.note || "";
  const cls = {o: "ok", m: "mid", b: "bad", "-": "na"}, t = el("table", "days"), h = el("tr"); h.appendChild(el("th"));
  D.ent.days.forEach(d => h.appendChild(el("th", null, d))); t.appendChild(h);
  Object.entries(D.ent.rows).forEach(([e, row]) => { const tr = el("tr"); tr.appendChild(el("th", "e", e));
    [...row].forEach(c => { const td = el("td"); td.appendChild(el("span", "sq " + cls[c])); tr.appendChild(td); }); t.appendChild(tr); });
  $("entrances").appendChild(t); }
"""


def _json(d):
    return json.dumps(d, ensure_ascii=False).replace("</", "<\\/")


def page(d):
    """d — the dict from subwrap.me_data."""
    return ('<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="robots" content="noindex,nofollow"><title>' + html.escape(d["title"]) + '</title><link rel="icon" type="image/svg+xml" href="/favicon.svg">' + FONTS +
            f"<style>{CSS}</style></head><body>{BODY}<script>const D = {_json(d)};{JS}</script></body></html>")


# ---------- the block on the subscription page ----------
# The subscription page is React (Mantine). A script puts the block between the first card (name and expiry) and
# the second («Установка»), with that card's class so it looks native. No cards within 30 s — no block.
BLOCK_CSS = """
.animated-background{display:none!important} html,body{background:#151922!important}   /* the animated grid behind the page distracts */
.fn-me{padding:22px 24px!important}
.fn-me .fn-nums{display:flex;gap:32px;flex-wrap:wrap}
.fn-me .fn-nums span{display:block;color:#9aa3b2;font-size:13px}
.fn-me .fn-nums b{font-size:22px;font-weight:600;font-variant-numeric:tabular-nums}
.fn-me .fn-hint{margin-top:14px;padding:11px 14px;border-radius:12px;background:#2a2414;color:#ffe2a0;font-size:15px}
.fn-me .fn-hint b{color:#ffd77a}
.fn-me .fn-more{display:inline-block;align-self:flex-start;width:auto;margin-top:16px;padding:10px 18px;border-radius:12px;background:#2fb8c8;color:#0d1e22;font-weight:600;text-decoration:none}
.fn-me .fn-more:hover{background:#5fe0ee}
"""

BLOCK_JS = r"""
(function () {
  const D = __D__;
  const el = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; };
  function build(cardClass) {
    const s = el("div", cardClass + " fn-me"), n = el("div", "fn-nums");
    [["в " + D.month_in, D.month], ["за всё время", D.life], ["устройства", D.devices + (D.limit ? " из " + D.limit : "")]].forEach(([a, b]) => {
      const d = el("div"); d.append(el("span", null, a), el("b", null, b)); n.appendChild(d); });
    s.appendChild(n);
    if (D.hint) { const h = el("div", "fn-hint"); h.append(el("b", null, D.hint[0]), " " + D.hint[1]); s.appendChild(h); }
    const a = el("a", "fn-more", "Моя статистика"); a.href = D.me; s.appendChild(a);
    return s;
  }
  let tries = 0;
  const t = setInterval(() => {
    const cards = document.querySelectorAll("#root .mantine-Card-root");
    // React may redraw the column: for the first 30 s put the block back if it disappears
    if (cards.length >= 2 && !document.querySelector(".fn-me")) cards[0].after(build(cards[1].className));
    if (++tries > 120) clearInterval(t);
  }, 250);
})();
"""


def block(d):
    return f"<style>{BLOCK_CSS}</style><script>{BLOCK_JS.replace('__D__', _json(d))}</script>"
