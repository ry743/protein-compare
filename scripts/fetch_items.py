#!/usr/bin/env python3
"""楽天市場商品検索APIからプロテイン商品を取得し、data/items.json に保存する。

環境変数:
  RAKUTEN_APP_ID        楽天ウェブサービスのアプリID（必須）
  RAKUTEN_ACCESS_KEY    アクセスキー（必須）
  RAKUTEN_AFFILIATE_ID  楽天アフィリエイトID（任意。あれば報酬つきURLが返る）
  SITE_URL              公開ページのURL（楽天側に登録したものと同じ）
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

# 末尾の日付は版番号。変わった場合は公式ドキュメントで確認して書き換える。
ENDPOINT = "https://openapi.rakuten.co.jp/ichibams/api/IchibaItem/Search/20220601"
SITE_URL = os.environ.get("SITE_URL", "https://ry743.github.io/protein-compare/")
OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "items.json")

# (グループ名, 検索キーワード)
QUERIES = [
    ("ホエイ", "ホエイプロテイン"),
    ("ホエイ", "ホエイプロテイン 3kg"),
    ("ソイ", "ソイプロテイン"),
    ("WPI", "WPI プロテイン"),
]
PAGES_PER_QUERY = 2          # 1ページ30件
REQUEST_INTERVAL_SEC = 1.5   # 429(混雑)を避けるための間隔

# 商品名にこれらが入っていたら対象外（プロテイン本体ではないもの）
EXCLUDE_WORDS = [
    "バー", "シェイカー", "ボトル", "スプーン", "クッキー", "ドリンク", "飲料", "グミ", "チョコ",
    "ヨーグルト", "ペット", "犬", "猫", "ケース", "BCAA", "EAA", "クレアチン", "マルトデキストリン",
    "ラーメン", "パスタ", "スナック", "パン", "ケーキ",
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


def build_item(raw, group):
    name = raw.get("itemName", "")
    if not is_target(name):
        return None
    grams = parse_grams(name)
    price = raw.get("itemPrice")
    if not grams or not isinstance(price, int) or price <= 0:
        return None
    return {
        "name": name,
        "shop": raw.get("shopName", ""),
        "price": price,
        "grams": grams,
        "per_kg": int(round(price / grams * 1000)),
        "group": group,
        "url": raw.get("affiliateUrl") or raw.get("itemUrl", ""),
        "review_avg": raw.get("reviewAverage"),
        "review_count": raw.get("reviewCount"),
        "code": raw.get("itemCode") or raw.get("itemUrl", ""),
    }


def fetch(keyword, page, app_id, access_key, affiliate_id):
    params = {
        "applicationId": app_id,
        "keyword": keyword,
        "hits": 30,
        "page": page,
        "sort": "-reviewCount",
        "format": "json",
        "formatVersion": 2,
    }
    if affiliate_id:
        params["affiliateId"] = affiliate_id
    # accessKey の渡し方は公式ドキュメントの現行仕様に合わせて調整が必要な場合がある。
    headers = {
        "Referer": SITE_URL,
        "Origin": "%s://%s" % (urllib.parse.urlparse(SITE_URL).scheme, urllib.parse.urlparse(SITE_URL).netloc),
        "User-Agent": "protein-compare/1.0",
        "Authorization": "Bearer " + access_key,
    }
    url = ENDPOINT + "?" + urllib.parse.urlencode(params)
    for attempt in range(4):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as res:
                return json.load(res)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:300]
            if e.code == 429 and attempt < 3:
                time.sleep(5 * (2 ** attempt))
                continue
            # URL（キーを含みうる）は表示しない
            raise RuntimeError("HTTP %s: %s" % (e.code, body))
    raise RuntimeError("retry limit")


def main():
    app_id = os.environ.get("RAKUTEN_APP_ID", "").strip()
    access_key = os.environ.get("RAKUTEN_ACCESS_KEY", "").strip()
    affiliate_id = os.environ.get("RAKUTEN_AFFILIATE_ID", "").strip()
    if not app_id or not access_key:
        print("RAKUTEN_APP_ID と RAKUTEN_ACCESS_KEY を設定してください。", file=sys.stderr)
        return 1

    items, seen, ok_calls = [], set(), 0
    for group, keyword in QUERIES:
        for page in range(1, PAGES_PER_QUERY + 1):
            try:
                data = fetch(keyword, page, app_id, access_key, affiliate_id)
                ok_calls += 1
            except Exception as e:
                print("取得失敗 (%s, p%d): %s" % (keyword, page, e), file=sys.stderr)
                time.sleep(REQUEST_INTERVAL_SEC)
                continue
            for raw in data.get("Items", []):
                raw = raw.get("Item", raw)  # formatVersion=1 の形にも対応
                item = build_item(raw, group)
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
