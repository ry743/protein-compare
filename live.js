/* 記事内の「いまのランキング」を、data/*.json から描画する */
(function () {
  "use strict";
  function yen(n) { return Number(n).toLocaleString("ja-JP"); }
  function h(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function clean(s) {
    return String(s || "").replace(/【[^】]*】/g, " ").replace(/^[^｜]{0,40}(まで|クーポン|ポイント)[^｜]*｜/, "").replace(/\s+/g, " ").trim();
  }
  function cut(s, n) { return s.length > n ? s.slice(0, n) + "…" : s; }
  var cache = {};
  function load(src) {
    if (!cache[src]) cache[src] = fetch("data/" + src + ".json").then(function (r) { return r.json(); });
    return cache[src];
  }
  function render(box, items) {
    var d = box.dataset, sort = d.sort || "price", n = +(d.n || 8);
    var list = items.filter(function (it) {
      if (d.group && it.group !== d.group) return false;
      if (d.cat && it.category !== d.cat) return false;
      if (d.ming && !(it.grams >= +d.ming)) return false;
      if (d.maxg && !(it.grams && it.grams <= +d.maxg)) return false;
      if (d.minrev && !((it.review_count || 0) >= +d.minrev)) return false;
      return true;
    });
    function per30(it) { return it.per_kg ? it.per_kg * 30 / 1000 : null; }
    if (d.src === "items" && sort === "price") list = list.filter(function (it) { return per30(it) != null; }).sort(function (a, b) { return per30(a) - per30(b); });
    else if (sort === "price") list = list.sort(function (a, b) { return a.price - b.price; });
    else if (sort === "reviews") list = list.sort(function (a, b) { return (b.review_count || 0) - (a.review_count || 0); });
    else if (sort === "rating") list = list.filter(function (it) { return (it.review_count || 0) >= 10; }).sort(function (a, b) { return (b.review_avg || 0) - (a.review_avg || 0) || (b.review_count || 0) - (a.review_count || 0); });
    var seen = {};
    list = list.filter(function (it) { var k = (it.shop || "") + "|" + it.price + "|" + (it.grams || it.kg || ""); if (seen[k]) return false; seen[k] = 1; return true; });
    list = list.slice(0, n);
    box.textContent = "";
    if (!list.length) { box.appendChild(h("p", "note", "条件に合う商品が、いまは見つかりませんでした。")); return; }
    var ol = h("ol", "lv-list");
    list.forEach(function (it) {
      var li = h("li", "lv-item");
      if (it.image) {
        var ia = h("a", "lv-img");
        if (it.url) { ia.href = it.url; ia.target = "_blank"; ia.rel = "noopener sponsored"; }
        ia.setAttribute("tabindex", "-1"); ia.setAttribute("aria-hidden", "true");
        var im = document.createElement("img");
        im.src = it.image; im.alt = ""; im.loading = "lazy"; im.width = 72; im.height = 72; im.referrerPolicy = "no-referrer";
        im.onerror = function () { ia.style.display = "none"; li.classList.add("noimg"); };
        ia.appendChild(im); li.appendChild(ia);
      }
      var body = h("div", "lv-body");
      var a = h("a", "lv-name", cut(clean(it.name), 44));
      if (it.url) { a.href = it.url; a.target = "_blank"; a.rel = "noopener sponsored"; }
      body.appendChild(a);
      var meta = [];
      if (it.shop) meta.push(it.shop);
      if (it.review_count) meta.push("★" + (it.review_avg || "-") + "（" + yen(it.review_count) + "件）");
      body.appendChild(h("div", "lv-meta", meta.join("　")));
      var p = h("div", "lv-price");
      if (d.src === "items" && per30(it) != null) {
        var b = h("b", null, "¥" + (per30(it) >= 100 ? yen(Math.round(per30(it))) : per30(it).toFixed(1)));
        p.appendChild(b); p.appendChild(h("span", null, " / 1食30g　総額 ¥" + yen(it.price)));
      } else { p.appendChild(h("b", null, "¥" + yen(it.price))); }
      body.appendChild(p);
      li.appendChild(body);
      ol.appendChild(li);
    });
    box.appendChild(ol);
  }
  document.querySelectorAll(".live").forEach(function (box) {
    var src = box.dataset.src || "items";
    load(src).then(function (j) { render(box, j.items || []); })
      .catch(function () { box.textContent = "データを読み込めませんでした。しばらくしてからもう一度開いてください。"; });
  });
})();
