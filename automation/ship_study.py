"""ほかのセラーの発送の便を調べる（読むだけ・12/17 00:40 オーナー「セラー配送方法は?FDX？ebayspeed Pak？economy？」）。
Browse の検索（セラーで絞る）で品を選び、getItem の shippingOptions（便の名前・送料・届く日）を読む。eBay の画面は開かない。"""
import collections, json, os, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, save_json

SELLERS = ["everyday.gj.shop", "kiyoshi_378", "ange_rose_japan", "havanaicejapan", "aleloz-35"]
CATS = ["1", "220", "246", "625", "11450", "293", "1249", "267", "11116"]
H = {"X-EBAY-C-MARKETPLACE-ID": "EBAY_US", "X-EBAY-C-ENDUSERCTX": "contextualLocation=country=US,zip=10001"}


def main():
    eb = Ebay()
    out = {"時刻": jst(), "店": {}}
    for s in SELLERS:
        ids = []
        for c in CATS:
            try:
                _, j = eb.call("GET", "/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode({"category_ids": c, "filter": "sellers:{%s}" % s, "limit": 50}), kind="app", headers=H)
            except EbayError:
                continue
            for it in j.get("itemSummaries", []) or []:
                if ((it.get("seller") or {}).get("username") or "").lower() == s.lower() and it["itemId"] not in ids:
                    ids.append(it["itemId"])
            if len(ids) >= 40:
                break
        rows = []
        for iid in ids[:40]:
            try:
                _, it = eb.call("GET", "/buy/browse/v1/item/" + urllib.parse.quote(iid), kind="app", headers=H)
            except EbayError as e:
                print(s, iid, err_text(e)[:120]); continue
            for so in it.get("shippingOptions") or []:
                rows.append({"price": (it.get("price") or {}).get("value"), "svc": so.get("shippingServiceCode"), "carrier": so.get("shippingCarrierCode"),
                             "type": so.get("type"), "cost": (so.get("shippingCost") or {}).get("value"), "min": so.get("minEstimatedDeliveryDate"),
                             "max": so.get("maxEstimatedDeliveryDate"), "loc": (it.get("itemLocation") or {}).get("country"),
                             "handling": (it.get("shippingOptions") or [{}])[0].get("fulfilledThrough"), "ret": ((it.get("returnTerms") or {}).get("returnsAccepted"))})
        out["店"][s] = rows
        c = collections.Counter((r["svc"], r["carrier"]) for r in rows)
        print(s, len(ids), c.most_common(6))
    save_json(os.path.join(ROOT, "data", "判定", "配送の研究.json"), out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
