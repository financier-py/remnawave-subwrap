// Personal page /me/<link>. Everything from the panel is set with textContent, never as HTML.
const D = JSON.parse(document.getElementById("data").textContent);
const $ = id => document.getElementById(id);

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

// sizes come in GB: 0.5 -> "512 МБ", 4.5 -> "4,5 ГБ", 1300 -> "1,3 ТБ"
const num = v => v >= 10 ? Math.round(v) : v.toFixed(1).replace(".", ",").replace(",0", "");
const gb = v => v < 1 ? Math.max(Math.round(v * 1024), v > 0 ? 1 : 0) + " МБ"
  : v >= 1024 ? num(v / 1024) + " ТБ" : num(v) + " ГБ";

document.title = D.title;
$("home").href = $("back").href = $("setup").href = D.setup;
$("brand").textContent = D.title;
$("name").textContent = D.name;
$("meta").textContent = D.meta;
if (D.hint) {
  $("hint").hidden = false;
  $("hint-b").textContent = D.hint[0];
  $("hint-t").textContent = D.hint[1];
}

// traffic: this month by day, then months
$("mlabel").textContent = "в " + D.month_in;
$("mval").textContent = D.month;
$("life").textContent = D.life;
$("days").textContent = D.days;

const chart = $("chart"), tt = $("tt");
const dayMax = Math.max(0.01, ...D.daily.filter(v => v != null));
D.daily.forEach((v, k) => {
  const day = k + 1, bar = el("div", "b" + (v == null ? " fut" : "")), i = el("i");
  i.style.height = v == null ? "2px" : Math.max(v / dayMax * 100, 1.5) + "%";
  bar.appendChild(i);
  if (day === 1 || day % 5 === 0) bar.appendChild(el("em", null, day));
  if (v != null) {   // days still ahead have no tooltip
    bar.tabIndex = 0;
    const show = () => {
      tt.textContent = "";
      tt.append(el("b", null, gb(v)), ` ${day} ${D.month_of}`);
      tt.style.display = "block";
      tt.style.left = (bar.offsetLeft + bar.offsetWidth / 2) + "px";
      tt.style.top = (bar.offsetHeight - i.offsetHeight - 22) + "px";
    };
    const hide = () => { tt.style.display = "none"; };
    bar.addEventListener("pointerenter", show);
    bar.addEventListener("focus", show);
    bar.addEventListener("pointerleave", hide);
    bar.addEventListener("blur", hide);
  }
  chart.appendChild(bar);
});

const monthMax = Math.max(0.01, ...D.months.map(x => x[1]));
D.months.forEach(([name, v]) => {
  const tr = el("tr"), td = el("td", "bar"), i = el("i");
  i.style.width = (v / monthMax * 100) + "%";
  td.appendChild(i);
  tr.append(el("th", null, name), td, el("td", "v", gb(v)));
  $("months").appendChild(tr);
});

// devices, newest first, and how many of the limit are used
$("devcount").textContent = D.devices.length;
if (D.limit) {
  $("devlimit").textContent = "из " + D.limit + " возможных";
  for (let k = 0; k < D.limit; k++) $("meter").appendChild(el("i", k < D.devices.length ? "on" : ""));
}
D.devices.forEach(x => {
  const row = el("div", "dev" + (x.old ? " old" : "")), name = el("div", "name", x.name);
  if (x.tag) name.appendChild(el("span", "tag", x.tag));
  row.append(name, el("div", "when", x.when), el("div", "sub", x.sub));
  $("devices").appendChild(row);
});

// optional: how each entrance worked by day, from people.json. Cells: o ok, m with interruptions, b down, - no data
if (!D.ent) {
  $("ent-sec").hidden = true;
} else {
  $("ent-title").textContent = D.ent.title || "Как работал VPN за неделю";
  $("ent-note").textContent = D.ent.note || "";
  const cls = {o: "ok", m: "mid", b: "bad", "-": "na"}, table = el("table", "days"), head = el("tr");
  head.appendChild(el("th"));
  D.ent.days.forEach(d => head.appendChild(el("th", null, d)));
  table.appendChild(head);
  Object.entries(D.ent.rows).forEach(([name, cells]) => {
    const tr = el("tr");
    tr.appendChild(el("th", "e", name));
    [...cells].forEach(c => {
      const td = el("td");
      td.appendChild(el("span", "sq " + cls[c]));
      tr.appendChild(td);
    });
    table.appendChild(tr);
  });
  $("entrances").appendChild(table);
}
