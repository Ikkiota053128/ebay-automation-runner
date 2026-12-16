"""送料を分ける：eBay で変えたのに記録・台帳に残らなかった品を、eBay から読み直して記録と台帳を合わせる（12/17 00:31・保存の失敗の直し）。
- 写しの配送ポリシー（名前が「Ship 5.99 US」で始まる）を使っている出品中の品で、data/判定/送料を分ける.json に無い品が対象。
- 台帳の売値が前の値段、オファーの値段が新しい値段。GetItem で値段と送料を確かめてから書く。"""
import os, re, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, notify, read_ledger, save_ledger, num

P = os.path.join(ROOT, "data", "判定", "送料を分ける.json")


def main():
    eb = Ebay()
    rec = load_json(P, {"品": {}, "ポリシー": {}})
    _, pl = eb.call("GET", "/sell/account/v1/fulfillment_policy?marketplace_id=EBAY_US")
    copies = {}
    for f in pl.get("fulfillmentPolicies") or []:
        m = re.match(r"Ship ([\d.]+) US (\d+)", f.get("name") or "")
        if m:
            copies[f["fulfillmentPolicyId"]] = (float(m.group(1)), m.group(2))
            rec["ポリシー"][m.group(2)] = f["fulfillmentPolicyId"]
    print("写しのポリシー", copies)
    rows = read_ledger()
    n = 0
    for r in rows:
        if r.get("状態") != "出品中" or not r.get("offerId") or r["SKU"] in rec["品"]:
            continue
        try:
            _, o = eb.call("GET", "/sell/inventory/v1/offer/" + r["offerId"])
            pid = (o.get("listingPolicies") or {}).get("fulfillmentPolicyId")
            if pid not in copies:
                continue
            charge, orig = copies[pid]
            new = num(((o.get("pricingSummary") or {}).get("price") or {}).get("value"))
            x = eb.trading("GetItem", "<ItemID>%s</ItemID><DetailLevel>ReturnAll</DetailLevel>" % r.get("eBayの出品ID"))
            live_p = num((re.findall(r"<CurrentPrice[^>]*>([^<]*)</CurrentPrice>", x) or [""])[0])
            costs = [num(v) for v in re.findall(r"<ShippingServiceCost[^>]*>([^<]*)</ShippingServiceCost>", x)]
            if live_p is None or abs(live_p - new) > 0.005 or charge not in costs:
                print("✗", r["SKU"], "eBay と合わない", live_p, new, costs)
                continue
            old = num(r.get("売値(ドル)"))
            rec["品"][r["SKU"]] = {"送料_ドル": charge, "前の売値": old, "新しい売値": new, "時刻": jst(), "前のポリシー": orig, "メモ": "記録の直し"}
            r["売値(ドル)"] = "%.2f" % new
            r["最後に値段を変えた日時"] = jst()
            r["メモ"] = ((r.get("メモ") or "") + " 送料$%.2fを別にもらう（前の売値$%s）%s" % (charge, old, jst()[5:16])).strip()
            n += 1
            print("✓", r["SKU"], old, "→", new)
        except EbayError as e:
            print("✗", r["SKU"], err_text(e)[:200])
    save_json(P, rec)
    if n:
        save_ledger(rows, ["売値(ドル)", "最後に値段を変えた日時", "メモ"], "送料を分ける（記録の直し）")
    notify("【送料を分ける・記録の直し】%s %d品" % (jst(), n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
