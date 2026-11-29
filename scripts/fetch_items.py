#!/usr/bin/env python3
"""Yahoo!ショッピング 商品検索API(v3)からプロテイン商品を取得し、data/items.json に保存する。

環境変数:
  YAHOO_CLIENT_ID  Yahoo! JAPAN Developer Network の Client ID（必須）
  VC_SID, VC_PID   バリューコマースの sid / pid（任意。両方あると商品リンクをアフィリエイト用に変換する）
  DEBUG_EXTRACT    "1" のとき、タンパク質含有率の読み取り結果を標準出力に表示する（調整用）
"""
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

ENDPOINT = "https://shopping.yahooapis.jp/ShoppingWebService/V3/itemSearch"
OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "items.json")

# (グループ名, 検索キーワード)。グループ名は参考で、実際の種類は商品名から決める。
QUERIES = [
    ("ホエイ", "ホエイプロテイン"),
    ("ホエイ", "ホエイプロテイン 3kg"),
    ("ソイ", "ソイプロテイン"),
    ("WPI", "WPI プロテイン"),
]
PAGES_PER_QUERY = 2          # 1ページ30件
PER_PAGE = 30
REQUEST_INTERVAL_SEC = 1.5   # 公式の制限は「1クエリ/秒」。余裕をもたせる

# 商品名にこれらが入っていたら対象外（プロテイン本体ではないもの）
# （味の名前、たとえばチョコやクッキー＆クリームなどは、対象外にしない）
EXCLUDE_WORDS = [
    "プロテインバー", "シェイカー", "ボトル", "スプーン", "ドリンク", "飲料", "グミ",
    "ペット", "犬用", "猫用", "BCAA", "EAA", "クレアチン", "マルトデキストリン",
    "ラーメン", "パスタ", "スナック", "パンケーキ", "ホットケーキ",
    "ゲイナー", "ウェイトゲイン", "ウエイトゲイン", "マスゲイン",  # 増量用（炭水化物が多い）
]
WEIGHT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|キロ|g)", re.IGNORECASE)
MULTI_RE = re.compile(r"[×x✕*]\s*\d+|\d+\s*(個|袋|本|セット|パック|缶|箱)|セット|まとめ買い")

# --- タンパク質含有率の読み取り（商品説明文から。確実なものだけ採用する） ---
PROTEIN_WORD = r"(?:たんぱく質|タンパク質|蛋白質)"
# 例: 「たんぱく質含有率 80%」「タンパク質含有量：約85％以上」（「プロテイン30%OFF」のような値引きは拾わない）
PCT_RE = re.compile(PROTEIN_WORD + r"\s*(?:含有率|含有量|含有|純度)\s*[:：]?\s*(?:約|およそ)?\s*(\d{2,3}(?:\.\d+)?)\s*%")
# 例: 「1食(30g)あたり … たんぱく質 24.0g」
SERVING_RE = re.compile(r"1\s*(?:食|回|杯|スクープ|袋)(?:分|あたり|当たり|当り)?\s*[（(]?\s*(?:約)?\s*(\d+(?:\.\d+)?)\s*g")
LEADER = r"[\s:：・…\.．]*"   # 「たんぱく質・・・・74.4g」のような点線や空白
PROTEIN_G_RE = re.compile(PROTEIN_WORD + LEADER + r"(?:約)?\s*(\d+(?:\.\d+)?)\s*g")
# 例: 「100gあたり … エネルギー396kcal たんぱく質 74.4g」（100g中のg数 = 含有率%）
PER100_RE = re.compile(r"100\s*g\s*(?:当たり|あたり|当り|中|換算)?[^。]{0,80}?" + PROTEIN_WORD + LEADER + r"(?:約)?\s*(\d+(?:\.\d+)?)\s*g")
PCT_MIN, PCT_MAX = 20.0, 98.0
PER100_MIN = 50.0   # 100gあたり50g未満は、1食分の表示と区別できないので採用しない


def norm(s):
    return unicodedata.normalize("NFKC", s or "")


def parse_grams(name):
    """商品名から容量(g)を読む。1つに決まらないときは None を返す。"""
    n = norm(name)
    if MULTI_RE.search(n):
        return None
    found = WEIGHT_RE.findall(n)
    if len(found) != 1:
        return None
    value, unit = found[0]
    grams = float(value) * (1000 if unit.lower() in ("kg", "キロ") else 1)
    if not 200 <= grams <= 6000:
        return None
    return int(round(grams))


def is_target(name):
    n = norm(name)
    if "プロテイン" not in n:
        return False
    return not any(w.lower() in n.lower() for w in EXCLUDE_WORDS)


def classify(name, fallback):
    """検索キーワードではなく、商品名から種類を決める。"""
    n = norm(name).lower()
    has_whey = any(w in n for w in ("ホエイ", "ホェイ", "wpc", "wpi", "アイソレート"))
    if ("ソイ" in n or "大豆" in n) and not has_whey:
        return "ソイ"
    if "wpi" in n or "アイソレート" in n:
        return "WPI"
    if has_whey:
        return "ホエイ"
    return "その他"


def clean_text(s):
    return norm(re.sub(r"<[^>]+>", " ", s or ""))


def extract_protein_pct(text):
    """商品説明から、タンパク質含有率(%)を読む。確実なときだけ値を返し、迷ったら None。"""
    t = clean_text(text)
    pcts = {float(m) for m in PCT_RE.findall(t)}
    pcts = {p for p in pcts if PCT_MIN <= p <= PCT_MAX}
    if len(pcts) == 1:
        return pcts.pop()
    if len(pcts) > 1:
        return None
    per100 = {float(m) for m in PER100_RE.findall(t)}
    per100 = {p for p in per100 if PER100_MIN <= p <= PCT_MAX}
    if len(per100) == 1:
        return per100.pop()
    if len(per100) > 1:
        return None
    servings ={float(m) for m in SERVING_RE.findall(t)}
    proteins = {float(m) for m in PROTEIN_G_RE.findall(t)}
    if len(servings) == 1 and len(proteins) == 1:
        s, p = servings.pop(), proteins.pop()
        if s > 0:
            pct = p / s * 100
            if PCT_MIN <= pct <= PCT_MAX:
                return round(pct, 1)
    return None


def affiliate_url(url, sid, pid):
    if not (sid and pid and url):
        return url
    return "https://ck.jp.ap.valuecommerce.com/servlet/referral?sid=%s&pid=%s&vc_url=%s" % (
        urllib.parse.quote(sid, safe=""), urllib.parse.quote(pid, safe=""), urllib.parse.quote(url, safe=""))


def build_item(hit, group, sid="", pid=""):
    name = hit.get("name", "")
    if not is_target(name):
        return None
    group = classify(name, group)
    grams = parse_grams(name)
    price = hit.get("price")
    if not grams or not isinstance(price, int) or price <= 0:
        return None
    seller = hit.get("seller") or {}
    review = hit.get("review") or {}
    image = hit.get("image") or {}
    pct = extract_protein_pct((hit.get("description") or "") + " " + (hit.get("headLine") or ""))
    per_kg = int(round(price / grams * 1000))
    return {
        "name": name,
        "shop": seller.get("name", ""),
        "price": price,
        "grams": grams,
        "per_kg": per_kg,
        "protein_pct": pct,
        "per_kg_protein": int(round(per_kg / (pct / 100))) if pct else None,
        "group": group,
        "url": affiliate_url(hit.get("url", ""), sid, pid),
        "image": (hit.get("exImage") or {}).get("url") or image.get("medium") or image.get("small") or "",
        "review_avg": review.get("rate"),
        "review_count": review.get("count"),
        "code": hit.get("code") or hit.get("url", ""),
    }


def fetch(keyword, page, client_id):
    params = {
        "appid": client_id,
        "query": keyword,
        "results": PER_PAGE,
        "start": (page - 1) * PER_PAGE + 1,
        "sort": "-review_count",
        "in_stock": "true",
        "image_size": 300,
    }
    url = ENDPOINT + "?" + urllib.parse.urlencode(params)
    for attempt in range(4):
        req = urllib.request.Request(url, headers={"User-Agent": "protein-compare/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=20) as res:
                return json.load(res)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:300]
            if e.code == 429 and attempt < 3:
                time.sleep(5 * (2 ** attempt))
                continue
            # URL（Client IDを含む）は表示しない
            raise RuntimeError("HTTP %s: %s" % (e.code, body))
    raise RuntimeError("retry limit")


def debug_report(items_with_text):
    """含有率の読み取りを調整するための表示。商品説明の該当箇所だけを短く出す。"""
    total = len(items_with_text)
    hit = sum(1 for _, _, pct in items_with_text if pct)
    print("[debug] 含有率を読めた商品: %d / %d" % (hit, total))
    shown = 0
    for name, text, pct in items_with_text:
        t = clean_text(text)
        spots = [m.start() for m in re.finditer(PROTEIN_WORD, t)][:2]
        if not spots and shown >= 6:
            continue
        snippets = [t[max(0, s - 25): s + 55].replace("\n", " ") for s in spots]
        print("[debug] %s | 読取=%s | %s" % (name[:28], pct, " // ".join(snippets) if snippets else "(たんぱく質の記載なし)"))
        shown += 1
        if shown >= 30:
            break


def main():
    client_id = os.environ.get("YAHOO_CLIENT_ID", "").strip()
    sid = os.environ.get("VC_SID", "").strip()
    pid = os.environ.get("VC_PID", "").strip()
    if not client_id:
        print("YAHOO_CLIENT_ID を設定してください。", file=sys.stderr)
        return 1

    items, seen, ok_calls, debug_rows = [], set(), 0, []
    for group, keyword in QUERIES:
        for page in range(1, PAGES_PER_QUERY + 1):
            try:
                data = fetch(keyword, page, client_id)
                ok_calls += 1
            except Exception as e:
                print("取得失敗 (%s, p%d): %s" % (keyword, page, e), file=sys.stderr)
                time.sleep(REQUEST_INTERVAL_SEC)
                continue
            for hit in data.get("hits", []):
                item = build_item(hit, group, sid, pid)
                if item and item["code"] not in seen:
                    seen.add(item["code"])
                    items.append(item)
                    debug_rows.append((item["name"], (hit.get("description") or "") + " " + (hit.get("headLine") or ""), item["protein_pct"]))
            time.sleep(REQUEST_INTERVAL_SEC)

    if ok_calls == 0:
        print("すべての取得に失敗したため、既存のデータを残します。", file=sys.stderr)
        return 1

    if os.environ.get("DEBUG_EXTRACT") == "1":
        debug_report(debug_rows)

    items.sort(key=lambda x: x["per_kg"])
    jst = timezone(timedelta(hours=9))
    out = {"updated": datetime.now(jst).strftime("%Y-%m-%d %H:%M"), "sample": False, "items": items}
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("%d 件を保存しました。（アフィリエイト変換: %s）" % (len(items), "あり" if sid and pid else "なし"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
