#!/usr/bin/env python3
"""Yahoo!ショッピング 商品検索API(v3)から筋トレ用品を取得し、data/gear.json に保存する。

fetch_items.py の取得・リンク変換の関数を使う。
環境変数: YAHOO_CLIENT_ID（必須）, VC_SID / VC_PID（任意）
"""
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_items import affiliate_url, fetch, norm, MULTI_RE  # noqa: E402

OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "gear.json")
PAGES_PER_QUERY = 2
REQUEST_INTERVAL_SEC = 1.5

# カテゴリ名, 検索語, 商品名に必要な語（どれか）, 除外語
COMMON_EXCLUDE = ["おもちゃ", "玩具", "子供用", "キッズ", "ミニチュア", "フィギュア", "ステッカー", "中古", "アダルト"]
CATEGORIES = [
    ("ダンベル", ["可変式ダンベル", "ダンベル"], ["ダンベル"],
     ["スタンド", "ラック", "ベンチ", "ケトルベル", "ケース", "カバー", "ハンドグリップ", "収納", "ウォーターバッグ", "ウォーターバック", "ウォーター", "水を入れ"]),
    ("トレーニングマット", ["トレーニングマット", "ヨガマット"], ["マット"],
     ["ジョイントマット", "玄関", "キッチン", "犬", "ペット", "車", "バスマット", "ベビー", "プレイマット"]),
    ("プッシュアップバー", ["プッシュアップバー"], ["プッシュアップ", "腕立て"], ["ボード"]),
    ("リストストラップ", ["リストストラップ 筋トレ"], ["ストラップ", "リストラップ", "パワーグリップ"], ["カメラ", "スマホ", "ネック"]),
    ("トレーニングベルト", ["トレーニングベルト 筋トレ"], ["ベルト"], ["腹巻", "ダイエットベルト", "骨盤", "コルセット", "ズボン", "ファッション"]),
    ("シェイカー", ["プロテインシェイカー"], ["シェイカー"], ["カクテル", "バー用品"]),
]
TOTAL_RE = re.compile(r"合計\s*(\d+(?:\.\d+)?)\s*(?:kg|キロ)", re.IGNORECASE)
KG_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:kg|キロ)", re.IGNORECASE)
PAIR_RE = re.compile(r"ペア|両手|左右|2個|2本|二個|一組|1組|セット")


def parse_kg(name):
    """ダンベル用: 商品の総重量。「合計Nkg」と書かれていればその値、重量が1つだけでセットでもなければその値。
    セットやペアで合計が書かれていない商品は None（1kg単価を出さない）。"""
    n0 = norm(name)
    tm = TOTAL_RE.findall(n0)
    if len(set(tm)) == 1:   # 「2個セット 合計20kg」のように、合計の重量が書かれている
        kg = float(tm[0])
        return kg if 0.5 <= kg <= 200 else None
    n = re.sub(r"(?<!\d)1\s*(?:個|本)", " ", n0)
    if MULTI_RE.search(n) or PAIR_RE.search(n):
        return None
    ms = KG_RE.findall(n)
    if len(ms) != 1:
        return None
    kg = float(ms[0])
    return kg if 0.5 <= kg <= 100 else None


def build(hit, category, must, excl, sid, pid):
    name = hit.get("name", "")
    n = norm(name)
    if not any(w in n for w in must):
        return None
    if any(w in n for w in excl + COMMON_EXCLUDE):
        return None
    price = hit.get("price")
    if not isinstance(price, int) or price <= 0:
        return None
    review = hit.get("review") or {}
    image = hit.get("image") or {}
    kg = parse_kg(name) if category == "ダンベル" else None
    return {
        "name": name,
        "shop": (hit.get("seller") or {}).get("name", ""),
        "price": price,
        "category": category,
        "kg": kg,
        "per_kg": int(round(price / kg)) if kg else None,
        "url": affiliate_url(hit.get("url", ""), sid, pid),
        "image": (hit.get("exImage") or {}).get("url") or image.get("medium") or image.get("small") or "",
        "review_avg": review.get("rate"),
        "review_count": review.get("count"),
        "code": hit.get("code") or hit.get("url", ""),
    }


def main():
    client_id = os.environ.get("YAHOO_CLIENT_ID", "").strip()
    sid = os.environ.get("VC_SID", "").strip()
    pid = os.environ.get("VC_PID", "").strip()
    if not client_id:
        print("YAHOO_CLIENT_ID を設定してください。", file=sys.stderr)
        return 1
    items, seen, ok_calls = [], set(), 0
    for category, queries, must, excl in CATEGORIES:
        for q in queries:
            for page in range(1, PAGES_PER_QUERY + 1):
                try:
                    data = fetch(q, page, client_id)
                    ok_calls += 1
                except Exception as e:
                    print("取得失敗 (%s, p%d): %s" % (q, page, e), file=sys.stderr)
                    time.sleep(REQUEST_INTERVAL_SEC)
                    continue
                for hit in data.get("hits", []):
                    it = build(hit, category, must, excl, sid, pid)
                    if it and it["code"] not in seen:
                        seen.add(it["code"])
                        items.append(it)
                time.sleep(REQUEST_INTERVAL_SEC)
    if ok_calls == 0:
        print("すべての取得に失敗したため、既存のデータを残します。", file=sys.stderr)
        return 1
    jst = timezone(timedelta(hours=9))
    out = {"updated": datetime.now(jst).strftime("%Y-%m-%d %H:%M"), "items": items}
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    by = {}
    for it in items:
        by[it["category"]] = by.get(it["category"], 0) + 1
    print("保存: %d件 %s" % (len(items), by))
    return 0


if __name__ == "__main__":
    sys.exit(main())
