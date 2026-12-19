"""セラーの発送の分け方を読む（読むだけ・手で動かす）。12/19 14:59 オーナー「セラーの分析して！ebay speed PakとFDX両方使いかた!セラーはどのように分けている？」
- data/判定/アニメセラーの分析.json の品（無ければ SHIP_SELLER のセラーの出品）から、値段の幅がばらけるように選び、
  Browse の getItem を「アメリカの買い手」「イギリス」「オーストラリア」の場所で読んで、送り方（会社・便・送料・届く日）を記録する。
- 結果は data/判定/セラーの発送の分析.json。eBay の画面は開かない。"""
import collections, json, os, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json

N = int(os.environ.get("SHIP_N", "160") or 160)
SELLER = os.environ.get("SHIP_SELLER", "").strip()
ALL = [x.strip() for x in os.environ.get("SHIP_SELLERS", "").split(",") if x.strip()]
eb = Ebay()
src = load_json(os.path.join(ROOT, "data", "判定", "アニメセラーの分析.json"), {}) or {}
items = src.get("品") or []
if SELLER and SELLER != src.get("セラー"):
    items = []
    prm = {"q": "japan", "filter": "sellers:{%s}" % SELLER, "limit": 200}
    _, j = eb.call("GET", "/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode(prm), kind="app", headers={"X-EBAY-C-MARKETPLACE-ID": "EBAY_US"})
    for x in j.get("itemSummaries") or []:
        items.append({"id": x["itemId"], "title": x.get("title"), "price": float((x.get("price") or {}).get("value") or 0), "cat": ""})
seller = SELLER or src.get("セラー")
items = sorted([x for x in items if x.get("price")], key=lambda x: x["price"])
step = max(1, len(items) // N)
pick = items[::step][:N]
LOC = {"US": "country%3DUS%2Czip%3D10001", "GB": "country%3DGB%2Czip%3DSW1A1AA", "AU": "country%3DAU%2Czip%3D2000"}
MKT = {"US": "EBAY_US", "GB": "EBAY_GB", "AU": "EBAY_AU"}
out = []
for i, x in enumerate(pick):
    r = {"値段": x["price"], "タイトル": (x.get("title") or "")[:90], "カテゴリ": x.get("cat"), "送り方": {}}
    for c, ctx in LOC.items():
        if c != "US" and i % 4:   # イギリス・オーストラリアは4品に1品だけ（回数を使いすぎない）
            continue
        try:
            _, it = eb.call("GET", "/buy/browse/v1/item/" + urllib.parse.quote(x["id"]), kind="app",
                            headers={"X-EBAY-C-MARKETPLACE-ID": MKT[c], "X-EBAY-C-ENDUSERCTX": "contextualLocation=" + ctx})
        except EbayError as e:
            r["送り方"][c] = "読めない：" + err_text(e)[:120]; continue
        r["送り方"][c] = [{"会社": o.get("shippingCarrierCode"), "便": o.get("shippingServiceCode"), "種類": o.get("type"),
                         "送料": (o.get("shippingCost") or {}).get("value"), "早い日": (o.get("minEstimatedDeliveryDate") or "")[:10],
                         "遅い日": (o.get("maxEstimatedDeliveryDate") or "")[:10]} for o in it.get("shippingOptions") or []]
        if c == "US":
            r["送る国"] = {"入れる": [z.get("regionName") for z in (it.get("shipToLocations") or {}).get("regionIncluded") or []][:12],
                         "外す": [z.get("regionName") for z in (it.get("shipToLocations") or {}).get("regionExcluded") or []][:30]}
            r["重さの項目"] = [a.get("value") for a in it.get("localizedAspects") or [] if "weight" in (a.get("name") or "").lower()][:1]
            r["カテゴリ"] = r["カテゴリ"] or it.get("categoryPath")
    out.append(r)
# まとめ：アメリカの便ごとの件数・値段の幅
agg = collections.defaultdict(list)
for r in out:
    us = r["送り方"].get("US")
    if isinstance(us, list):
        for o in us:
            agg["%s / %s" % (o["会社"], o["便"])].append(r["値段"])
summ = {k: {"件": len(v), "値段の最小": min(v), "値段の真ん中": sorted(v)[len(v) // 2], "値段の最大": max(v)} for k, v in sorted(agg.items(), key=lambda kv: -len(kv[1]))}
RES = {"時刻": jst(), "セラー": seller, "読んだ品": len(out), "アメリカの便": summ, "品": out}
save_json(os.path.join(ROOT, "data", "判定", "セラーの発送の分析_%s.json" % seller), RES)
print("ok", seller, len(out))
