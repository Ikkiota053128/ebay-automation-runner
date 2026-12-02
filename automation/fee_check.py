"""手数料の確かめ（読むだけ）。12/02 19:06 オーナー「12月1日私の手数料上がっていないかも確認して！」
- Fulfillment API の注文から、売上（pricingSummary.total）と eBay の手数料（totalMarketplaceFee）だけを読み、注文ごとの手数料の率を PT の日付で並べる。
- 買い手の欄・注文番号は読まない・残さない（SKU と金額だけ）。結果：data/経理/手数料の確かめ.json"""
import datetime as dt, json, os, sys
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, save_json

PT = ZoneInfo("America/Los_Angeles")
eb = Ebay()
since = (dt.datetime.now(PT) - dt.timedelta(days=int(os.environ.get("FEE_DAYS", "30")))).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
out = {"時刻": jst(), "注文": [], "エラー": None}
off = 0
while True:
    try:
        _, j = eb.call("GET", "/sell/fulfillment/v1/order?filter=creationdate:%%5B%s..%%5D&limit=200&offset=%d" % (since, off))
    except EbayError as e:
        out["エラー"] = err_text(e)[:300]
        break
    for o in j.get("orders", []):
        tot = float(((o.get("pricingSummary") or {}).get("total") or {}).get("value") or 0)
        fee = (o.get("totalMarketplaceFee") or {}).get("value")
        fee = float(fee) if fee not in (None, "") else None
        out["注文"].append({
            "日付PT": dt.datetime.fromisoformat(o["creationDate"].replace("Z", "+00:00")).astimezone(PT).strftime("%Y-%m-%d"),
            "支払い": o.get("orderPaymentStatus"), "キャンセル": (o.get("cancelStatus") or {}).get("cancelState"),
            "SKU": [li.get("sku") for li in o.get("lineItems", [])],
            "売上_ドル": tot, "手数料_ドル": fee, "手数料の率_%": round(100 * fee / tot, 2) if fee is not None and tot else None})
    off += 200
    if off >= int(j.get("total") or 0):
        break
out["注文"].sort(key=lambda x: x["日付PT"])
save_json(os.path.join(ROOT, "data", "経理", "手数料の確かめ.json"), out)
print("done", len(out["注文"]), out["エラー"])
