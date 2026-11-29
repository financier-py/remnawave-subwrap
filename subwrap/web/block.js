// Block on the subscription page: this month, all time, devices, a hint and a link to the personal page.
// The page is a React (Mantine) app. The block goes after the first card (name and expiry) and takes the class
// of the second one so it looks the same. If the cards don't show up in 30 s, there is no block.
(function () {
  const D = JSON.parse(document.getElementById("fn-me-data").textContent);

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function build(cardClass) {
    const block = el("div", cardClass + " fn-me"), nums = el("div", "fn-nums");
    const items = [
      ["в " + D.month_in, D.month],
      ["за всё время", D.life],
      ["устройства", D.devices + (D.limit ? " из " + D.limit : "")],
    ];
    items.forEach(([label, value]) => {
      const d = el("div");
      d.append(el("span", null, label), el("b", null, value));
      nums.appendChild(d);
    });
    block.appendChild(nums);
    if (D.hint) {
      const h = el("div", "fn-hint");
      h.append(el("b", null, D.hint[0]), " " + D.hint[1]);
      block.appendChild(h);
    }
    const more = el("a", "fn-more", "Моя статистика");
    more.href = D.me;
    block.appendChild(more);
    return block;
  }

  let tries = 0;
  const timer = setInterval(() => {
    const cards = document.querySelectorAll("#root .mantine-Card-root");
    // React can re-render the column, so keep putting the block back for 30 s
    if (cards.length >= 2 && !document.querySelector(".fn-me")) cards[0].after(build(cards[1].className));
    if (++tries > 120) clearInterval(timer);
  }, 250);
})();
