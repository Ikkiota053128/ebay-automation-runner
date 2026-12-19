"""売れた数と出品中の数の比べ（読むだけ・12/19 19:18 オーナー「はい」）。
オーナーが送った Terapeak の売れた品を足す前に、eBay の今の出品（日本のセラー・即決）のうち
英語の言葉が全部タイトルにある品の数を数え、売れた数 ÷ 出品中 が 0.5 未満の品を「足さない」にする（比べるのは売れた2個の品だけ。3個以上はいつも足す）。
入力 data/判定/売れた比べ_入力.json {"品":[{"語":日本語, "英語":英語, "売れた":個, "種類":フィギュアなど}]}
出力 data/判定/売れた比べ.json（語ごとに 出品中・比・足す）。足すのは Claude が出力を見て行う。"""
import os, re, sys, json, urllib.parse
sys.path.insert(0, os.path.dirname(__file__))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json

LINE = 0.5
FEW = 20  # 日本の出品中がこれ以下なら比にかかわらず足す（12/19 19:36 オーナー「両方やって！」・19:36「20品ぐらいまでは足して！」）
eb = Ebay()
inp = load_json(os.path.join(ROOT, "data", "判定", "売れた比べ_入力.json"), {}) or {}
out = []


def words(q):
    return [w for w in re.findall(r"[a-z0-9]+", q.lower()) if len(w) >= 2 or w.isdigit()]


for it in inp.get("品", []):
    q = it.get("英語") or ""
    sold = int(it.get("売れた") or 0)
    prm = {"q": q, "filter": "buyingOptions:{FIXED_PRICE},itemLocationCountry:JP", "limit": 200}
    try:
        _, j = eb.call("GET", "/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode(prm), kind="app",
                       headers={"X-EBAY-C-MARKETPLACE-ID": "EBAY_US",
                                "X-EBAY-C-ENDUSERCTX": "contextualLocation=country=US,zip=10001"})
    except EbayError as e:
        out.append(dict(it, 結果="読めない " + err_text(e)[:150], 足す=None)); continue
    ws = words(q)
    hit = [x for x in j.get("itemSummaries", []) if all(w in words(x.get("title") or "") for w in ws)]
    n = len(hit)
    ratio = round(sold / n, 2) if n else None
    ok = sold >= 3 or n <= FEW or (ratio is not None and ratio >= LINE)  # 3個以上はいつも足す（比べるのは2個の品だけ）
    out.append(dict(it, 出品中=n, 比=ratio, 足す=ok,
                    例=[(x.get("price") or {}).get("value") for x in hit[:5]]))
    print(("足す " if ok else "外す ") + f"{it.get('語')} 売れた{sold} 出品中{n} 比{ratio}")

save_json(os.path.join(ROOT, "data", "判定", "売れた比べ.json"), {"時刻": str(jst())[:16], "線": LINE, "品": out})
print("終わり", len(out))
