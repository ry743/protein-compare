# -*- coding: utf-8 -*-
"""記事データ(scripts/articles_*.py)から記事HTML・記事一覧・サイトマップを生成する。"""
import os, re, sys, glob, importlib, urllib.parse as u
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
BASE = "https://ry743.github.io/protein-compare/"
SID, PID_Y, PID_X = "3790498", "892763473", "892763644"
DATE = "2026-12-10"

def rd(p): return open(os.path.join(ROOT, p), encoding="utf-8").read()
def wr(p, s): open(os.path.join(ROOT, p), "w", encoding="utf-8").write(s)

def vc(pid, target):
    return f"https://ck.jp.ap.valuecommerce.com/servlet/referral?sid={SID}&pid={pid}&vc_url=" + u.quote(target, safe="")
def yahoo(kw): return vc(PID_Y, "https://shopping.yahoo.co.jp/search?p=" + u.quote(kw, safe=""))
def xebio(kw): return vc(PID_X, "https://www.supersports.com/ja-jp/xebio/products/?keyword=" + u.quote(kw, safe=""))

ARTS = []
for f in sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "articles_*.py"))):
    m = importlib.import_module(os.path.basename(f)[:-3]); ARTS += m.ARTICLES
slugs = [a["slug"] for a in ARTS]
assert len(slugs) == len(set(slugs)), "slug重複"

tmpl = rd("whey-what.html")
HEAD = tmpl.split("<h1>")[0]
CATS = {"p": "プロテイン", "t": "トレーニング", "g": "トレーニング用品"}
MAIN = '<a href="./">ランキングに戻る</a><a href="articles.html">記事一覧</a><a href="guide-types.html">ホエイ・ソイ・WPIの違い</a><a href="guide-choose.html">プロテインの選び方</a><a href="train-start.html">自宅筋トレの始め方</a><a href="train-gear.html">最初にそろえる道具</a><a href="gear.html">トレーニング用品の比較</a><a href="about.html">運営者情報・プライバシー</a>'
FOOT = f"<footer>{MAIN}</footer>\n"
FOOT_TAIL = tmpl[tmpl.index("</footer>") + len("</footer>"):]

def head(title, desc, slug):
    h = HEAD
    h = re.sub(r"<title>.*?</title>", f"<title>{title}｜プロテインリサーチ</title>", h)
    h = re.sub(r'(<meta name="description" content=")[^"]*', lambda m: m.group(1) + desc, h)
    h = re.sub(r'(og:description" content=")[^"]*', lambda m: m.group(1) + desc, h)
    h = re.sub(r'(og:title" content=")[^"]*', lambda m: m.group(1) + title, h)
    h = h.replace("whey-what.html", slug + ".html")
    return h

def related(a):
    rel = a.get("rel") or []
    same = [x["slug"] for x in ARTS if x["cat"] == a["cat"] and x["slug"] != a["slug"]]
    i = slugs.index(a["slug"])
    pool = [x for x in rel if x in slugs and x != a["slug"]]
    for s in same[i % max(1, len(same)):] + same:
        if len(pool) >= 3: break
        if s not in pool: pool.append(s)
    return pool[:3]

def buy_block(a):
    kw, label = a["buy"]
    return ('<p class="buy-lead">▼ 実際の価格とレビューを見てみる</p>\n<div class="buy">'
            f'<a class="shop" href="{yahoo(kw)}" target="_blank" rel="noopener sponsored"><span class="m">人気の{label}を見る</span><span class="s">Yahoo!ショッピングで価格・レビューをチェック</span></a>'
            f'<a class="shop xb" href="{xebio(kw)}" target="_blank" rel="noopener sponsored"><span class="m">スーパースポーツゼビオで見る</span></a></div>\n')

def live_block(a):
    out = ""
    for w in a.get("live", []):
        attrs = " ".join(f'data-{k}="{v}"' for k, v in w.items() if k != "title")
        out += f'<h2>{w["title"]}</h2>\n<div class="live" {attrs}>読み込み中…</div>\n'
    out += '<p class="note">価格・在庫・送料は変わります。購入前に、ショップのページで確認してください。このサイトに載せている商品は、Yahoo!ショッピングの掲載情報を、毎日更新したものです。</p>\n'
    return out

CREDIT = '<span style="margin:15px 15px 15px 15px"><a href="https://developer.yahoo.co.jp/sitemap/">Webサービス by Yahoo! JAPAN</a></span>\n'

def page(a):
    t = {x["slug"]: x for x in ARTS}
    body = f'<h1>{a["title"]}</h1>\n<p class="note">このページは広告（アフィリエイトリンク）を含みます。</p>\n<p>{a["lead"]}</p>\n'
    for h2, html in a["secs"]:
        body += f"<h2>{h2}</h2>\n{html}\n"
    if a.get("live"): body += live_block(a)
    for h2, html in a.get("tailsecs", []): body += f"<h2>{h2}</h2>\n{html}\n"
    if a.get("buy"): body += buy_block(a)
    rel = "".join(f'<li><a href="{s}.html">{t[s]["title"]}</a></li>' for s in related(a))
    body += f"<h2>あわせて読みたい</h2>\n<ul>{rel}</ul>\n"
    note = "このページは一般的な情報で、広告（アフィリエイトリンク）を含みます。"
    if a["cat"] in "pt": note += "持病のある方や体調に不安のある方は、医師や管理栄養士などに相談してください。"
    body += f'<p class="note">{note}</p>\n'
    if a["cat"] == "p": body += '<a class="cta" href="./">1食あたりの安い順でプロテインを見る</a>\n\n'
    elif a["cat"] == "g": body += '<a class="cta" href="gear.html">トレーニング用品を比較して見る</a>\n\n'
    else: body += '<a class="cta" href="train-gear.html">最初にそろえたい道具を見る</a>\n\n'
    tail = FOOT_TAIL
    if a.get("live"): tail = CREDIT + '<script src="live.js?v=3"></script>\n' + tail
    return head(a["title"], a["desc"], a["slug"]) + body + FOOT + tail

for a in ARTS: wr(a["slug"] + ".html", page(a))

# 記事一覧
idx = "<h1>記事一覧</h1>\n<p>プロテインとトレーニングについての記事です。気になるテーマから読んでください。</p>\n"
fixed = {"p": [("whey-what", "乳清タンパク（ホエイ）とは？"), ("whey-vs-soy", "ホエイとソイはどっちがいい？目的別の選び方"), ("wpi-vs-wpc", "WPIとWPCの違い"), ("protein-timing", "プロテインはいつ飲む？タイミングの考え方"), ("protein-amount", "プロテインは1日何杯？量の目安と考え方"), ("guide-types", "ホエイ・ソイ・WPIプロテインの違い"), ("guide-choose", "プロテインの選び方")],
         "t": [("train-start", "自宅筋トレの始め方")], "g": [("train-gear", "筋トレ初心者が最初にそろえたい道具")]}
for c, name in CATS.items():
    idx += f"<h2>{name}</h2>\n<ul>" + "".join(f'<li><a href="{s}.html">{t}</a></li>' for s, t in fixed[c]) + "".join(f'<li><a href="{a["slug"]}.html">{a["title"]}</a></li>' for a in ARTS if a["cat"] == c and not a.get("fixed") and a["slug"] not in ("wpi-vs-wpc",)) + "</ul>\n"
idx += '<a class="cta" href="./">1食あたりの安い順でプロテインを見る</a>\n\n'
wr("articles.html", head("記事一覧", "プロテインの選び方・飲み方、自宅トレーニングの始め方、トレーニング用品の選び方の記事一覧です。", "articles") + idx + FOOT + FOOT_TAIL)

# サイトマップ
base_pages = ["", "gear.html", "gear-dumbbell.html", "gear-mat.html", "guide-types.html", "guide-choose.html", "train-start.html", "train-gear.html", "whey-what.html", "whey-vs-soy.html", "protein-timing.html", "protein-amount.html", "articles.html", "about.html"]
urls = base_pages + [a["slug"] + ".html" for a in ARTS if a["slug"] + ".html" not in base_pages]
wr("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "".join(f"<url><loc>{BASE}{p}</loc><lastmod>{DATE}</lastmod></url>\n" for p in urls) + "</urlset>\n")

# 既存ページに「記事一覧」リンクを追加（初回のみ）
for f in ["index.html", "about.html", "guide-types.html", "guide-choose.html", "train-start.html", "train-gear.html", "whey-what.html", "whey-vs-soy.html", "protein-timing.html", "protein-amount.html"]:
    t = rd(f); n = t
    if "articles.html" not in n:
        if "<footer>" in n: n = n.replace('<footer><a href="./">ランキングに戻る</a>', '<footer><a href="./">ランキングに戻る</a><a href="articles.html">記事一覧</a>', 1)
        if f == "index.html": n = n.replace('<li><a href="whey-what.html">', '<li><a href="articles.html">記事一覧（すべての記事）</a></li><li><a href="whey-what.html">', 1)
    if n != t: wr(f, n)
print(len(ARTS), "articles built")
