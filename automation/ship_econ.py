"""アメリカあての送料を SpeedPAK Economy・送料無料にする試し（12/19 15:14 オーナー「全て試して！2週間見て！」）。
売れた品（JoJo の MASTERLISE Plus）と yamaten のように、アメリカは SpeedPAK Economy の送料無料で出す。
- 送料を別にもらっている（$5.99・SpeedPAK Expedited）フィギュアのうち、タイトルの比べ（data/判定/タイトルの比べ.json の 試す）に入っていない品から20品。
- その品の配送ポリシーの写しを作り、アメリカあての便（DOMESTIC）だけ SpeedPAK Economy・送料無料（ほかの国・発送日数・送る国はそのまま）。
- 値段は $5.99 上げる（合計は同じ・利益も同じ）。値下げ交渉もそろえる。説明文の Tracked shipping → Free shipping。
- GetItem で値段と送料0を読み直す。data/判定/送料を分ける.json の品は 送料_ドル 0（ship_split が分け直さない・フロアに送料を入れない）。
- 記録は data/判定/送料の比べ.json。ECON_DRY=1 ならドライラン。"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, read_ledger, save_ledger, settings, floor_price, best_offer_terms, num, notify

N = int(os.environ.get("ECON_N", "20"))
DRY = os.environ.get("ECON_DRY", "") == "1"
P = os.path.join(ROOT, "data", "判定", "送料を分ける.json")
PE = os.path.join(ROOT, "data", "判定", "送料の比べ.json")


def econ_code(eb):
    x = eb.trading("GeteBayDetails", "<DetailName>ShippingServiceDetails</DetailName>")
    best = None
    for blk in re.findall(r"<ShippingServiceDetails>(.*?)</ShippingServiceDetails>", x, flags=re.S):
        d = (re.findall(r"<Description>([^<]*)</Description>", blk) or [""])[0]
        c = (re.findall(r"<ShippingService>([^<]*)</ShippingService>", blk) or [""])[0]
        if "speedpak" in (d + c).lower() and "economy" in (d + c).lower() and "<ValidForSellingFlow>true" in blk and "<InternationalService>true" not in blk:
            best = c
    return best


def main():
    eb = Ebay(); cfg = settings()
    rec = load_json(P, {"品": {}, "ポリシー": {}})
    ec = load_json(PE, {"品": {}, "ポリシー": {}})
    title_test = {x["SKU"] for x in (load_json(os.path.join(ROOT, "data", "判定", "タイトルの比べ.json"), {}) or {}).get("試す", [])}
    code = econ_code(eb)
    print("SpeedPAK Economy の便の名前", code)
    if not code:
        print("SpeedPAK Economy の便が見つからない"); return 1
    rows = read_ledger()
    live = sorted([r for r in rows if r.get("状態") == "出品中" and r["SKU"].startswith("GFG-") and r.get("offerId")
                   and (rec["品"].get(r["SKU"]) or {}).get("送料_ドル") and r["SKU"] not in title_test and r["SKU"] not in ec["品"]], key=lambda r: r["SKU"])
    pick = live[::2][:N]
    out = {"時刻": jst(), "ドライラン": DRY, "便": code, "結果": []}
    for r in pick:
        sku = r["SKU"]; charge = float(rec["品"][sku]["送料_ドル"])
        try:
            _, o = eb.call("GET", "/sell/inventory/v1/offer/" + r["offerId"])
            pol = o.get("listingPolicies") or {}
            pid = pol.get("fulfillmentPolicyId")
            if pid not in ec["ポリシー"]:
                _, fp = eb.call("GET", "/sell/account/v1/fulfillment_policy/" + pid)
                n = 0
                for opt in fp.get("shippingOptions") or []:
                    if opt.get("optionType") == "DOMESTIC":
                        for sv in opt.get("shippingServices") or []:
                            sv["shippingServiceCode"] = code; sv["freeShipping"] = True
                            sv["shippingCost"] = {"value": "0.00", "currency": "USD"}; n += 1
                if not n:
                    raise RuntimeError("アメリカあての便が見つからない（ポリシー %s）" % pid)
                for k in ("fulfillmentPolicyId", "warnings"):
                    fp.pop(k, None)
                fp["name"] = ("Econ Free US %s" % pid)[:64]
                fp["description"] = "アメリカ SpeedPAK Economy 送料無料の試し（12/19）・%s の写し" % pid
                if DRY:
                    ec["ポリシー"][pid] = "（ドライラン）"
                else:
                    _, made = eb.call("POST", "/sell/account/v1/fulfillment_policy", fp)
                    nid = made.get("fulfillmentPolicyId")
                    _, chk = eb.call("GET", "/sell/account/v1/fulfillment_policy/" + nid)
                    dom = [sv for opt in chk.get("shippingOptions") or [] if opt.get("optionType") == "DOMESTIC" for sv in opt.get("shippingServices") or []]
                    if not dom or any(sv.get("shippingServiceCode") != code or not sv.get("freeShipping") for sv in dom):
                        raise RuntimeError("写しのポリシーが SpeedPAK Economy・送料無料になっていない")
                    ec["ポリシー"][pid] = nid
                    save_json(PE, ec)
            nid = ec["ポリシー"][pid]
            old = num(r.get("売値(ドル)")) or num(((o.get("pricingSummary") or {}).get("price") or {}).get("value"))
            new = round(old + charge, 2)
            common._SHIP_SPLIT = dict(rec["品"], **{sku: {"送料_ドル": 0}})
            fpn = floor_price(dict(r), cfg)
            common._SHIP_SPLIT = None
            if fpn and new < fpn - 0.005:
                new = fpn
            item = {"SKU": sku, "前の値段": old, "新しい値段": new, "フロア": fpn, "ポリシー": "%s→%s" % (pid, nid)}
            if DRY:
                out["結果"].append(item); continue
            o["pricingSummary"]["price"] = {"value": "%.2f" % new, "currency": "USD"}
            pol["fulfillmentPolicyId"] = nid
            pol["bestOfferTerms"] = best_offer_terms(r, cfg, new, fp=fpn)
            o["listingPolicies"] = pol
            if o.get("listingDescription"):
                o["listingDescription"] = o["listingDescription"].replace("&#128230; Tracked shipping", "&#128230; Free shipping").replace("📦 Tracked shipping", "📦 Free shipping")
            for k in ("offerId", "status", "listing"):
                o.pop(k, None)
            eb.call("PUT", "/sell/inventory/v1/offer/" + r["offerId"], o, headers={"Content-Language": "en-US"})
            x = eb.trading("GetItem", "<ItemID>%s</ItemID><DetailLevel>ReturnAll</DetailLevel>" % r.get("eBayの出品ID"))
            live_p = num((re.findall(r"<CurrentPrice[^>]*>([^<]*)</CurrentPrice>", x) or [""])[0])
            svc = re.findall(r"<ShippingServiceOptions>.*?<ShippingService>([^<]*)</ShippingService>.*?<ShippingServiceCost[^>]*>([^<]*)</ShippingServiceCost>", x, flags=re.S)
            if live_p is None or abs(live_p - new) > 0.005:
                raise RuntimeError("出品の値段が $%s のまま" % live_p)
            if not any(s == code and num(c) == 0 for s, c in svc):
                raise RuntimeError("出品のアメリカの便が SpeedPAK Economy・送料0になっていない（%s）" % svc)
            r["売値(ドル)"] = "%.2f" % new
            r["最後に値段を変えた日時"] = jst()
            r["メモ"] = ((r.get("メモ") or "") + " アメリカSpeedPAK Economy送料無料の試し（前の売値$%.2f）%s" % (old, jst()[5:16])).strip()
            rec["品"][sku] = dict(rec["品"][sku], **{"送料_ドル": 0, "Economy無料": jst()})
            save_json(P, rec)
            ec["品"][sku] = {"前の売値": old, "新しい売値": new, "時刻": jst(), "前のポリシー": pid, "ポリシー": nid}
            save_json(PE, ec)
            item["結果"] = "✓"
        except (EbayError, RuntimeError) as e:
            item = {"SKU": sku, "結果": "✗ " + (err_text(e) if isinstance(e, EbayError) else str(e))[:400]}
        out["結果"].append(item)
    if not DRY and any(x.get("結果") == "✓" for x in out["結果"]):
        save_ledger(rows, ["売値(ドル)", "最後に値段を変えた日時", "メモ"], "送料の比べ")
    ec.setdefault("説明", "12/19 15:14 オーナー「全て試して！2週間見て！」：アメリカ SpeedPAK Economy 送料無料（品）と、SpeedPAK Expedited $5.99（ほかのフィギュア）を2週間比べる")
    save_json(PE, ec)
    save_json(os.path.join(ROOT, "data", "判定", "送料の比べ_結果.json"), out)
    ok = sum(1 for x in out["結果"] if x.get("結果") == "✓")
    msg = "【送料の比べ】%s %s %d品（成功 %d）便 %s" % (jst(), "ドライラン" if DRY else "本番", len(out["結果"]), ok, code)
    print(msg)
    for x in out["結果"]:
        print(x)
    if out["結果"]:
        notify(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
