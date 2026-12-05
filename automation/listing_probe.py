"""決まった品の出品の様子を読む（読むだけ）。12/01：在庫0にも終了にもできない12品の原因を調べる。
PROBE_SKU（カンマ区切り）の品ごとに、オファーの状態・在庫・出品（GetItem の ListingStatus・数量・売れた数）を data/判定/出品の様子.json に残す。"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, read_ledger, save_json
eb = Ebay()
led = {r["SKU"]: r for r in read_ledger()}
out = {"時刻": jst(), "品": []}
for s in [x for x in os.environ.get("PROBE_SKU", "").split(",") if x]:
    r = led.get(s, {})
    row = {"SKU": s, "台帳の offerId": r.get("offerId"), "台帳の出品ID": r.get("eBayの出品ID")}
    try:
        row["オファー"] = [{k: o.get(k) for k in ("offerId", "status", "availableQuantity", "listing", "categoryId")} for o in eb.offers_of(s)]
    except EbayError as e:
        row["オファーのエラー"] = err_text(e)[:500]
    try:
        _it = eb.inventory_item(s)
        row["在庫"] = (_it.get("availability") or {})
        row["在庫の項目"] = ((_it.get("product") or {}).get("aspects") or {})
    except EbayError as e:
        row["在庫のエラー"] = err_text(e)[:500]
    if r.get("eBayの出品ID"):
        x = eb.trading("GetItem", "<ItemID>%s</ItemID><IncludeItemSpecifics>true</IncludeItemSpecifics>" % r["eBayの出品ID"])
        row["出品の項目"] = dict(re.findall(r"<NameValueList><Name>([^<]*)</Name><Value>([^<]*)</Value>", x))
        g = lambda t: (re.search(r"<%s>([^<]*)</%s>" % (t, t), x) or [None, ""])[1]
        row["出品"] = {k: g(k) for k in ("Ack", "ListingStatus", "Quantity", "QuantitySold", "SKU", "EndTime", "ShortMessage")}
    out["品"].append(row)
save_json(os.path.join(ROOT, "data", "判定", "出品の様子.json"), out)
print("done", len(out["品"]))
