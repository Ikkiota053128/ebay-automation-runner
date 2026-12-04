"""配送ポリシーの点検（読むだけ）。12/04 14:55 オーナー「発送先アメリカなってる？」。
- 配送ポリシーの全部：送る先（含む・外す地域）・国際配送の方法・送料・発送日数。
- 出品中の品のオファーが、どの配送ポリシーを使っているか（数）。結果：data/判定/配送ポリシーの点検.json"""
import os, sys, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, save_json, read_ledger
eb = Ebay()
out = {"時刻": jst(), "ポリシー": [], "使われ方": {}, "エラー": []}
try:
    _, pj = eb.call("GET", "/sell/account/v1/fulfillment_policy?marketplace_id=EBAY_US")
    for fp in pj.get("fulfillmentPolicies", []):
        stl = fp.get("shipToLocations") or {}
        out["ポリシー"].append({
            "id": fp.get("fulfillmentPolicyId"), "名前": fp.get("name"),
            "発送日数": (fp.get("handlingTime") or {}).get("value"),
            "含む": [x.get("regionName") for x in stl.get("regionIncluded", []) or []],
            "外す_数": len(stl.get("regionExcluded", []) or []),
            "外す_一覧": [x.get("regionName") for x in stl.get("regionExcluded", []) or []],
            "外す_US": any(x.get("regionName") in ("US", "United States") for x in stl.get("regionExcluded", []) or []),
            "配送": [{"国内/国際": o.get("optionType"), "方法": [(s.get("shippingServiceCode"), (s.get("shippingCost") or {}).get("value"),
                     [x.get("regionName") for x in ((s.get("shipToLocations") or {}).get("regionIncluded") or [])]) for s in o.get("shippingServices", [])]}
                     for o in fp.get("shippingOptions", [])]})
except EbayError as e:
    out["エラー"].append(err_text(e)[:300])
cnt = collections.Counter()
for r in [r for r in read_ledger() if r.get("状態") == "出品中" and r.get("offerId")][:600]:
    try:
        _, o = eb.call("GET", "/sell/inventory/v1/offer/%s" % r["offerId"])
        k = str((o.get("listingPolicies") or {}).get("fulfillmentPolicyId"))
        cnt[k] += 1
        if k == "None":
            import re as _re
            x = eb.trading("GetItem", "<ItemID>%s</ItemID><DetailLevel>ReturnAll</DetailLevel>" % r.get("eBayの出品ID", "")) if r.get("eBayの出品ID") else ""
            out.setdefault("ポリシーなし", []).append({"SKU": r["SKU"], "送る先": _re.findall(r"<ShipToLocations>([^<]+)</ShipToLocations>", x)[:5],
                "外す": [e for e in _re.findall(r"<ExcludeShipToLocation>([^<]+)</ExcludeShipToLocation>", x) if e in ("US", "Americas", "North America")],
                "国際の配送": _re.findall(r"<InternationalShippingServiceOption>.*?<ShippingService>([^<]+)</ShippingService>", x, _re.S)[:3],
                "国内の配送": _re.findall(r"<ShippingServiceOptions>.*?<ShippingService>([^<]+)</ShippingService>", x, _re.S)[:3],
                "状態": (_re.search(r"<ListingStatus>([^<]+)</ListingStatus>", x) or [None, ""])[1]})
    except EbayError as e:
        cnt["読めない"] += 1
out["使われ方"] = dict(cnt)
save_json(os.path.join(ROOT, "data", "判定", "配送ポリシーの点検.json"), out)
print("done", len(out["ポリシー"]), dict(cnt), out["エラー"])
