#!/usr/bin/env python3
"""Yahoo!ショッピング 商品検索API(v3)からプロテイン商品を取得し、data/items.json に保存する。

環境変数:
  YAHOO_CLIENT_ID     Yahoo! JAPAN Developer Network の Client ID（必須）
  YAHOO_AFFILIATE_ID  バリューコマースのアフィリエイトID（任意。設定すると affiliate_type=vc で送る）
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

# (グループ名, 検索キーワード)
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


def build_item(hit, group):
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
    return {
        "name": name,
        "shop": seller.get("name", ""),
        "price": price,
        "grams": grams,
        "per_kg": int(round(price / grams * 1000)),
        "group": group,
        "url": hit.get("url", ""),
        "review_avg": review.get("rate"),
        "review_count": review.get("count"),
        "code": hit.get("code") or hit.get("url", ""),
    }


def fetch(keyword, page, client_id, affiliate_id):
    params = {
        "appid": client_id,
        "query": keyword,
        "results": PER_PAGE,
        "start": (page - 1) * PER_PAGE + 1,
        "sort": "-review_count",
        "in_stock": "true",
    }
    if affiliate_id:
        params["affiliate_type"] = "vc"
        params["affiliate_id"] = affiliate_id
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


def main():
    client_id = os.environ.get("YAHOO_CLIENT_ID", "").strip()
    affiliate_id = os.environ.get("YAHOO_AFFILIATE_ID", "").strip()
    if not client_id:
        print("YAHOO_CLIENT_ID を設定してください。", file=sys.stderr)
        return 1

    items, seen, ok_calls = [], set(), 0
    for group, keyword in QUERIES:
        for page in range(1, PAGES_PER_QUERY + 1):
            try:
                data = fetch(keyword, page, client_id, affiliate_id)
                ok_calls += 1
            except Exception as e:
                print("取得失敗 (%s, p%d): %s" % (keyword, page, e), file=sys.stderr)
                time.sleep(REQUEST_INTERVAL_SEC)
                continue
            for hit in data.get("hits", []):
                item = build_item(hit, group)
                if item and item["code"] not in seen:
                    seen.add(item["code"])
                    items.append(item)
            time.sleep(REQUEST_INTERVAL_SEC)

    if ok_calls == 0:
        print("すべての取得に失敗したため、既存のデータを残します。", file=sys.stderr)
        return 1

    items.sort(key=lambda x: x["per_kg"])
    jst = timezone(timedelta(hours=9))
    out = {"updated": datetime.now(jst).strftime("%Y-%m-%d %H:%M"), "sample": False, "items": items}
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("%d 件を保存しました。" % len(items))
    return 0


if __name__ == "__main__":
    sys.exit(main())
