"""送料を別にもらう試し（12/17 00:14 オーナー「ここやって」：kiyoshi_378 のように米国の送料を $5.99 にして、その分だけ品の値段を下げる。合計は同じ）。
- 出品中のフィギュア（GFG-）から SKU の順に1つおきに選んだ品（はじめは20品・10章のまず20件）。残りの品は今のまま（比べるため）。
- 品が使っている配送ポリシーの写しを作り、米国あての便だけ送料 $5.99（ほかの国・発送日数・送る国はそのまま）。
- オファー：配送ポリシーを写しに・値段を $5.99 下げる・値下げ交渉もそろえる・説明文の「Free shipping」を「Tracked shipping」に。
- 読み直し（GET オファー・GetItem の値段と送料）で確かめてから台帳の売値を直す。記録：data/判定/送料を分ける.json（common.ship_charge がフロアと利益に送料を入れる）。
- SHIP_SPLIT_DRY=1 ならドライラン（何も変えない）。
"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, notify, settings, read_ledger, save_ledger, num, best_offer_terms, floor_price
import common

CHARGE = float(os.environ.get("SHIP_CHARGE", "5.99"))
N = int(os.environ.get("SHIP_SPLIT_N", "20"))
DRY = os.environ.get("SHIP_SPLIT_DRY", "") == "1"
P = os.path.join(ROOT, "data", "判定", "送料を分ける.json")


def us_service(fp):
    """米国あての便（INTERNATIONAL の便のうち、送る先に US があるもの）"""
    hits = []
    for o in fp.get("shippingOptions") or []:
        if o.get("optionType") == "DOMESTIC":   # eBay US では米国あての便は DOMESTIC（SpeedPAK）
            hits += list(o.get("shippingServices") or [])
            continue
        for sv in o.get("shippingServices") or []:
            inc = [x.get("regionName") for x in ((sv.get("shipToLocations") or {}).get("regionIncluded") or [])]
            if "US" in inc or "United States" in inc:
                hits.append(sv)
    return hits


def main():
    eb = Ebay()
    cfg = settings()
    rec = load_json(P, {"品": {}, "ポリシー": {}})
    rows = read_ledger()
    live = sorted([r for r in rows if r.get("状態") == "出品中" and r["SKU"].startswith("GFG-") and r.get("offerId")], key=lambda r: r["SKU"])
    if os.environ.get("SHIP_SPLIT_ALL") == "1":   # 12/17 00:24 オーナー「残りも全て変えて」：出品中の全部の品（フィギュア以外も）
        live = sorted([r for r in rows if r.get("状態") == "出品中" and r.get("offerId") and not r["SKU"].startswith("STK-")], key=lambda r: r["SKU"])
        pick = [r for r in live if r["SKU"] not in rec["品"]][:N]
    else:
        pick = [r for i, r in enumerate(live) if i % 2 == 0 and r["SKU"] not in rec["品"]][:N]
    out = {"時刻": jst(), "ドライラン": DRY, "送料_ドル": CHARGE, "結果": []}
    for r in pick:
        sku = r["SKU"]
        try:
            _, o = eb.call("GET", "/sell/inventory/v1/offer/" + r["offerId"])
            pol = o.get("listingPolicies") or {}
            pid = pol.get("fulfillmentPolicyId")
            if pid in rec["ポリシー"].values():   # もう写しのポリシーになっている品（前の回で途中まで変わった品）
                rec["ポリシー"].setdefault(pid, pid)
            if pid not in rec["ポリシー"]:
                _, fp = eb.call("GET", "/sell/account/v1/fulfillment_policy/" + pid)
                svs = us_service(fp)
                if not svs:
                    raise RuntimeError("米国あての便が見つからない（ポリシー %s）%s" % (pid, json.dumps(fp.get("shippingOptions"), ensure_ascii=False)[:1500]))
                for sv in svs:
                    sv["freeShipping"] = False
                    sv["shippingCost"] = {"value": "%.2f" % CHARGE, "currency": "USD"}
                for k in ("fulfillmentPolicyId", "warnings"):
                    fp.pop(k, None)
                fp["name"] = ("Ship %.2f US %s" % (CHARGE, pid))[:64]
                fp["description"] = "送料を別にもらう試し（12/17）・%s の写し" % pid
                if DRY:
                    rec["ポリシー"][pid] = "（ドライラン）"
                else:
                    _, made = eb.call("POST", "/sell/account/v1/fulfillment_policy", fp)
                    nid = made.get("fulfillmentPolicyId")
                    _, chk = eb.call("GET", "/sell/account/v1/fulfillment_policy/" + nid)
                    if any(sv.get("freeShipping") or num((sv.get("shippingCost") or {}).get("value")) != CHARGE for sv in us_service(chk)):
                        raise RuntimeError("写しのポリシーの米国の送料が %.2f になっていない" % CHARGE)
                    rec["ポリシー"][pid] = nid
                    save_json(P, rec)
            nid = rec["ポリシー"][pid]
            old = num(r.get("売値(ドル)")) or num(((o.get("pricingSummary") or {}).get("price") or {}).get("value"))
            new = round(old - CHARGE, 2)
            row2 = dict(r)
            common._SHIP_SPLIT = dict(rec["品"], **{sku: {"送料_ドル": CHARGE}})
            fp_new = floor_price(row2, cfg)
            common._SHIP_SPLIT = None
            item = {"SKU": sku, "前の値段": old, "新しい値段": new, "フロア": fp_new, "ポリシー": "%s→%s" % (pid, nid)}
            if fp_new and new < fp_new - 0.005:
                new = fp_new
                item["新しい値段"] = new
                item["メモ"] = "フロアまで"
            if DRY:
                out["結果"].append(item); continue
            o["pricingSummary"]["price"] = {"value": "%.2f" % new, "currency": "USD"}
            pol["fulfillmentPolicyId"] = nid
            pol["bestOfferTerms"] = best_offer_terms(r, cfg, new, fp=fp_new)
            o["listingPolicies"] = pol
            if o.get("listingDescription"):
                o["listingDescription"] = o["listingDescription"].replace("&#128230; Free shipping", "&#128230; Tracked shipping").replace("📦 Free shipping", "📦 Tracked shipping")
            for k in ("offerId", "status", "listing"):
                o.pop(k, None)
            eb.call("PUT", "/sell/inventory/v1/offer/" + r["offerId"], o, headers={"Content-Language": "en-US"})
            x = eb.trading("GetItem", "<ItemID>%s</ItemID><DetailLevel>ReturnAll</DetailLevel>" % r.get("eBayの出品ID"))
            live_p = num((re.findall(r"<CurrentPrice[^>]*>([^<]*)</CurrentPrice>", x) or [""])[0])
            costs = [num(v) for v in re.findall(r"<ShippingServiceCost[^>]*>([^<]*)</ShippingServiceCost>", x)]
            if live_p is None or abs(live_p - new) > 0.005:
                raise RuntimeError("出品の値段が $%s のまま" % live_p)
            if CHARGE not in costs:
                raise RuntimeError("出品の送料に $%.2f が見えない（%s）" % (CHARGE, costs))
            r["売値(ドル)"] = "%.2f" % new
            r["最後に値段を変えた日時"] = jst()
            r["メモ"] = ((r.get("メモ") or "") + " 送料$%.2fを別にもらう試し（前の売値$%.2f）%s" % (CHARGE, old, jst()[5:16])).strip()
            rec["品"][sku] = {"送料_ドル": CHARGE, "前の売値": old, "新しい売値": new, "時刻": jst(), "前のポリシー": pid}
            save_json(P, rec)
            item["結果"] = "✓"
        except (EbayError, RuntimeError) as e:
            item = {"SKU": sku, "結果": "✗ " + (err_text(e) if isinstance(e, EbayError) else str(e))[:400]}
        out["結果"].append(item)
    if not DRY and any(x.get("結果") == "✓" for x in out["結果"]):
        save_ledger(rows, ["売値(ドル)", "最後に値段を変えた日時", "メモ"], "送料を分ける試し")
    save_json(os.path.join(ROOT, "data", "判定", "送料を分ける_結果.json"), out)
    ok = sum(1 for x in out["結果"] if x.get("結果") == "✓")
    msg = "【送料を分ける】%s %s %d品（成功 %d）" % (jst(), "ドライラン" if DRY else "本番", len(out["結果"]), ok)
    print(msg)
    for x in out["結果"]:
        print(x)
    if out["結果"]:
        notify(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
