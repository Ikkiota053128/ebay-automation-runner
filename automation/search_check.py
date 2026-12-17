"""検索の確かめ（読むだけ・12/17 19:36 オーナー「私の商品がない」）：検索の言葉で eBay の即決を送料込みの安い順に並べ、自分の出品が何番目かを見る。"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import Ebay, settings
eb = Ebay()
me = settings().get("店", {}).get("セラー名", "").lower()
for line in os.environ.get("Q", "").split("|"):
    q, _, ids = line.partition("@")
    if not q.strip():
        continue
    it = eb.browse(q.strip(), "buyingOptions:{FIXED_PRICE}")
    tot = lambda x: round(float(x["price"]["value"]) + float(((x.get("shippingOptions") or [{}])[0].get("shippingCost") or {}).get("value") or 0), 2)
    print("==", q.strip(), len(it), "品")
    for i, x in enumerate(sorted(it, key=tot), 1):
        mine = "★" if x["seller"]["username"].lower() == me else " "
        print(mine, i, tot(x), x.get("condition"), x["seller"]["username"], x.get("legacyItemId"), x["title"][:70])
    for iid in ids.split(","):
        if iid.strip():
            _, r = eb.call("GET", "/buy/browse/v1/item/get_item_by_legacy_id?legacy_item_id=" + iid.strip())
            print("自分の出品", iid, r.get("title"), r.get("price"), r.get("condition"), (r.get("estimatedAvailabilities") or [{}])[0].get("estimatedAvailabilityStatus"))
