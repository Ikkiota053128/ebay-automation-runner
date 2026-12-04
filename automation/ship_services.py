"""eBay US で選べる配送の便の一覧（読むだけ）。12/04 19:24 オーナー「アメリカはそのままでほかのくにはFDXはっそうにして！」の下調べ。
結果：data/判定/配送の便の一覧.json（FedEx・国際の便だけ）"""
import os, sys, re, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import Ebay, jst, save_json, ROOT
eb = Ebay()
x = eb.trading("GeteBayDetails", "<DetailName>ShippingServiceDetails</DetailName>")
out = []
for blk in re.findall(r"<ShippingServiceDetails>(.*?)</ShippingServiceDetails>", x, re.S):
    g = lambda t: (re.search(r"<%s>(.*?)</%s>" % (t, t), blk, re.S) or [None, ""])[1]
    code, desc = g("ShippingService"), g("Description")
    intl = g("InternationalService") == "true"
    if ("fedex" in (code + desc).lower()) or (intl and "Expedited" in code) or "OutsideUS" in code:
        out.append({"code": code, "名前": desc, "国際": intl, "日数": [g("ShippingTimeMin"), g("ShippingTimeMax")],
                    "出品に使える": g("ValidForSellingFlow"), "業者": g("ShippingCarrier")})
save_json(os.path.join(ROOT, "data", "判定", "配送の便の一覧.json"), {"時刻": jst(), "便": out})
print(len(out))
