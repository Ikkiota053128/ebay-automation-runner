"""アニメ・フィギュアのセラーの出品を分析する（読むだけ・手で動かす）。12/19 08:47 オーナー「この人のショップ分析して！私のショップに足りない商品は？どんな商品をおもにだしていている？アニメ系、ふいぎゅあけい」
- 出品の番号からセラーを読み（getItemByLegacyId）、そのセラーの出品中の品を Browse で読む（セラーで絞る・カテゴリごと）。
- 一部の品は getItem で「売れた数」（estimatedSoldQuantity）を読む。
- 結果は data/判定/アニメセラーの分析.json。eBay の画面は開かない。言葉は足さない（27章）。"""
import collections, os, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, save_json

ITEM = os.environ.get("ANA_ITEM", "").strip()
SELLER = os.environ.get("ANA_SELLER", "").strip()
DETAIL = int(os.environ.get("ANA_DETAIL", "250") or 250)
CATS = {"220": "おもちゃ・ホビー", "1": "コレクション", "1249": "ゲーム", "267": "本", "11233": "音楽", "45100": "エンタメ記念品", "2536": "トレカ", "11450": "服"}
H = {"X-EBAY-C-MARKETPLACE-ID": "EBAY_US"}
eb = Ebay()

if not SELLER and ITEM:
    _, it = eb.call("GET", "/buy/browse/v1/item/get_item_by_legacy_id?legacy_item_id=%s" % ITEM, kind="app", headers=H)
    SELLER = ((it.get("seller") or {}).get("username") or "").strip()
print("セラー", SELLER)
if not SELLER:
    sys.exit(1)

items, totals = {}, {}
for cid, cname in CATS.items():
    for page in range(25):
        prm = {"category_ids": cid, "filter": "sellers:{%s}" % SELLER, "limit": 200, "offset": page * 200}
        try:
            _, j = eb.call("GET", "/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode(prm), kind="app", headers=H)
        except EbayError as e:
            print("browse", cname, err_text(e)[:150])
            break
        if page == 0:
            totals[cname] = j.get("total") or 0
        its = j.get("itemSummaries") or []
        for x in its:
            x["_cat"] = cname
            items.setdefault(x.get("itemId"), x)
        if len(its) < 200:
            break
print("カテゴリごとの件数", totals, "読んだ", len(items))


def tot(x):
    sh = ((x.get("shippingOptions") or [{}])[0].get("shippingCost") or {}).get("value")
    return float((x.get("price") or {}).get("value") or 0), (None if sh is None else float(sh))


rows = []
for x in items.values():
    p, sh = tot(x)
    rows.append({"id": x.get("itemId"), "legacy": x.get("legacyItemId"), "title": x.get("title", ""), "price": p, "ship": sh,
                 "cond": x.get("condition", ""), "cat": ((x.get("categories") or [{}])[-1]).get("categoryName", ""),
                 "catTop": x["_cat"], "loc": (x.get("itemLocation") or {}).get("country", ""),
                 "created": x.get("itemCreationDate", ""), "buy": ",".join(x.get("buyingOptions") or [])})

# 売れた数（一部）：値段の高い順ではなく、カテゴリごとに満遍なく
rows.sort(key=lambda r: (r["catTop"], r["created"]))
pick = rows[:]
step = max(1, len(pick) // max(1, DETAIL))
for r in pick[::step][:DETAIL]:
    try:
        _, d = eb.call("GET", "/buy/browse/v1/item/%s" % urllib.parse.quote(r["id"]), kind="app", headers=H)
    except EbayError as e:
        print("getItem", err_text(e)[:100])
        continue
    ea = (d.get("estimatedAvailabilities") or [{}])[0]
    r["sold"] = ea.get("estimatedSoldQuantity")
    r["avail"] = ea.get("estimatedAvailableQuantity")
    r["handling"] = (d.get("shippingOptions") or [{}])[0].get("maxEstimatedDeliveryDate", "")

out = {"時刻": jst().strftime("%Y-%m-%d %H:%M JST"), "セラー": SELLER, "出品の番号": ITEM, "カテゴリごとの件数": totals,
       "読んだ品": len(rows), "売れた数を読んだ品": sum(1 for r in rows if "sold" in r), "品": rows}
save_json(os.path.join(ROOT, "data", "判定", "アニメセラーの分析.json"), out)
print("書いた", len(rows), "Browse", eb.browse_n)
