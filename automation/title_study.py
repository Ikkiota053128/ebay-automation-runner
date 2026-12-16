"""ほかのセラーのタイトルの形を調べる（読むだけ・手で動かす）。
12/16 22:30 オーナー「このセラーのタイトル構成分析して！」（nannanShop・everyday.gj.shop・kiyoshi_378）。
- Browse（セラーで絞る・大きいカテゴリごと）で出品中の品のタイトル・値段・カテゴリを読む。eBay の画面は開かない。
- 結果は data/判定/タイトルの研究.json（タイトルそのもの・数え方）。
"""
import json, os, re, statistics, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, save_json, browse_stopped

CANDS = {"nannanShop": ["nannanshop", "nannan_shop", "nannan.shop", "smileshopcamera", "smile_shop_camera", "smileshop.camera", "nannan-shop"]}
CATS = ["625", "14324", "293", "619", "1492", "1249", "220", "267", "11450", "11116", "1", "870", "58058", "11700", "888", "64482", "12576", "2984", "26395", "15032", "11232", "45100", "172008", "99", "237", "550", "260"]


def fetch(eb, seller):
    seen, out = set(), []
    for c in CATS:
        for off in (0, 200):
            prm = {"category_ids": c, "filter": "sellers:{%s}" % seller, "limit": 200, "offset": off}
            try:
                _, j = eb.call("GET", "/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode(prm), kind="app",
                               headers={"X-EBAY-C-MARKETPLACE-ID": "EBAY_US", "X-EBAY-C-ENDUSERCTX": "contextualLocation=country=US,zip=10001"})
            except EbayError as e:
                print(seller, c, err_text(e)[:150]); break
            items = j.get("itemSummaries", []) or []
            for it in items:
                if ((it.get("seller") or {}).get("username") or "").lower() != seller.lower():   # セラーで絞れていない返事は使わない
                    continue
                if it.get("itemId") in seen:
                    continue
                seen.add(it.get("itemId"))
                out.append({"title": it.get("title", ""), "price": float((it.get("price") or {}).get("value") or 0),
                            "cat": ((it.get("categories") or [{}])[0]).get("categoryName", ""), "cond": it.get("condition", ""),
                            "ship": ((it.get("shippingOptions") or [{}])[0].get("shippingCost") or {}).get("value")})
            if len(items) < 200:
                break
    return out


def main():
    eb = Ebay()
    if not eb.ready() or browse_stopped():
        print("鍵が無い・Browse が止まっている"); return 0
    res = {"時刻": jst(), "店": {}}
    for name, cands in CANDS.items():
        for s in cands:
            items = fetch(eb, s)
            print(name, s, len(items))
            if items:
                res["店"][name] = {"セラー": s, "品": items}
                break
        else:
            res["店"][name] = {"セラー": None, "品": []}
    p = os.path.join(ROOT, "data", "判定", "タイトルの研究.json")
    old = json.load(open(p)) if os.path.exists(p) else {"店": {}}
    old["店"].update(res["店"]); old["時刻"] = res["時刻"]
    save_json(p, old)
    return 0


if __name__ == "__main__":
    sys.exit(main())
