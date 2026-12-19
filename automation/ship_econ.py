"""アメリカあての送り方（12/19 15:17 オーナー「SpeedPAK Economy・SpeedPAK Expedited この2つ組み合わせて！高い商品は、FDXで送るようにして！」
→「$200 から」「Economy 無料＋Expedited $5.99」「出品中の全部と新しく出す品」「今の送料の計算を使う」）。
- 売値 $200 未満：アメリカは SpeedPAK Economy 送料無料＋SpeedPAK Expedited $5.99（買い手が選ぶ）。
- 売値 $200 以上：アメリカは FedEx（Expedited Shipping from outside US・送料無料）。
- 送料を別にもらっていた品（$5.99）は値段を $5.99 戻す（合計・利益は同じ）。新しく出した品は値段はそのまま。
- ほかの国・発送日数・送る国は今のポリシーのまま。送料の計算（フロア）は今の計算のまま（買い手が Economy を選ぶと送料0なので、もらう送料は0とする）。
（はじめの形：12/19 15:14 オーナー「全て試して！2週間見て！」）。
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

N = int(os.environ.get("ECON_N", "500"))
DRY = os.environ.get("ECON_DRY", "") == "1"
HIGH = float(os.environ.get("ECON_HIGH", "200"))
EXP = float(os.environ.get("ECON_EXP", "5.99"))
P = os.path.join(ROOT, "data", "判定", "送料を分ける.json")
PE = os.path.join(ROOT, "data", "判定", "アメリカの送り方.json")


def codes(eb):
    """ふつうに使える便の名前：SpeedPAK Economy・SpeedPAK Expedited・FedEx 用（Expedited Shipping from outside US）"""
    x = eb.trading("GeteBayDetails", "<DetailName>ShippingServiceDetails</DetailName>")
    out = {}
    for blk in re.findall(r"<ShippingServiceDetails>(.*?)</ShippingServiceDetails>", x, flags=re.S):
        d = (re.findall(r"<Description>([^<]*)</Description>", blk) or [""])[0]
        c = (re.findall(r"<ShippingService>([^<]*)</ShippingService>", blk) or [""])[0]
        if "<ValidForSellingFlow>true" not in blk or "<InternationalService>true" in blk:
            continue
        t = (d + " " + c).lower()
        if "speedpak" in t and "economy" in t:
            out["econ"] = c
        elif "speedpak" in t and "expedited" in t:
            out["exp"] = c
        elif "outside" in t and "expedited" in t and "speedpak" not in t:
            out["fedex"] = c
    return out


def make_policy(eb, ec, pid, kind, cd):
    key = "%s:%s" % (kind, pid)
    if key in ec["ポリシー"]:
        return ec["ポリシー"][key]
    _, fp = eb.call("GET", "/sell/account/v1/fulfillment_policy/" + pid)
    n = 0
    for opt in fp.get("shippingOptions") or []:
        if opt.get("optionType") != "DOMESTIC":
            continue
        base = dict((opt.get("shippingServices") or [{}])[0])
        for k in ("shippingServiceId",):
            base.pop(k, None)
        if kind == "SP":
            a = dict(base, shippingServiceCode=cd["econ"], freeShipping=True, shippingCost={"value": "0.00", "currency": "USD"}, sortOrder=1)
            b = dict(base, shippingServiceCode=cd["exp"], freeShipping=False, shippingCost={"value": "%.2f" % EXP, "currency": "USD"}, sortOrder=2)
            opt["shippingServices"] = [a, b]
        else:
            opt["shippingServices"] = [dict(base, shippingServiceCode=cd["fedex"], freeShipping=True, shippingCost={"value": "0.00", "currency": "USD"}, sortOrder=1)]
        n += 1
    if not n:
        raise RuntimeError("アメリカあての便が見つからない（ポリシー %s）" % pid)
    for k in ("fulfillmentPolicyId", "warnings"):
        fp.pop(k, None)
    fp["name"] = ("%s US %s" % ("SP Econ+Exp" if kind == "SP" else "FedEx", pid))[:64]
    fp["description"] = "アメリカの送り方（12/19）・%s の写し" % pid
    if DRY:
        return "（ドライラン）"
    _, made = eb.call("POST", "/sell/account/v1/fulfillment_policy", fp)
    nid = made.get("fulfillmentPolicyId")
    _, chk = eb.call("GET", "/sell/account/v1/fulfillment_policy/" + nid)
    dom = [sv.get("shippingServiceCode") for o in chk.get("shippingOptions") or [] if o.get("optionType") == "DOMESTIC" for sv in o.get("shippingServices") or []]
    want = [cd["econ"], cd["exp"]] if kind == "SP" else [cd["fedex"]]
    if sorted(dom) != sorted(want):
        raise RuntimeError("写しのポリシーの便がちがう（%s）" % dom)
    ec["ポリシー"][key] = nid
    ec["ポリシー"].setdefault("元", {})[nid] = pid
    save_json(PE, ec)
    return nid


def main():
    eb = Ebay(); cfg = settings()
    rec = load_json(P, {"品": {}, "ポリシー": {}})
    ec = load_json(PE, {"品": {}, "ポリシー": {}})
    ec.setdefault("ポリシー", {}).setdefault("元", {})
    cd = codes(eb)
    print("便の名前", cd)
    if not all(cd.get(k) for k in ("econ", "exp", "fedex")):
        print("便が見つからない"); notify("【アメリカの送り方】便の名前が見つからない %s" % cd); return 1
    split_pol = {v: k for k, v in (rec.get("ポリシー") or {}).items()}   # $5.99 の写し → 元のポリシー
    rows = read_ledger()
    live = sorted([r for r in rows if r.get("状態") == "出品中" and r.get("offerId") and not r["SKU"].startswith("STK-")], key=lambda r: r["SKU"])
    out = {"時刻": jst(), "ドライラン": DRY, "便": cd, "結果": []}
    done = 0
    for r in live:
        if done >= N:
            break
        sku = r["SKU"]
        try:
            _, o = eb.call("GET", "/sell/inventory/v1/offer/" + r["offerId"])
            pol = o.get("listingPolicies") or {}
            pid = pol.get("fulfillmentPolicyId")
            charge = float((rec["品"].get(sku) or {}).get("送料_ドル") or 0)
            old = num(((o.get("pricingSummary") or {}).get("price") or {}).get("value")) or num(r.get("売値(ドル)"))
            new = round(old + charge, 2)
            kind = "FX" if new >= HIGH else "SP"
            base = ec["ポリシー"]["元"].get(pid) or split_pol.get(pid) or pid
            nid = make_policy(eb, ec, base, kind, cd)
            if pid == nid and not charge:
                continue   # もうこの形
            done += 1
            common._SHIP_SPLIT = dict(rec["品"], **{sku: {"送料_ドル": 0}})
            fpn = floor_price(dict(r), cfg)
            common._SHIP_SPLIT = None
            if fpn and new < fpn - 0.005:
                new = fpn
            item = {"SKU": sku, "前の値段": old, "新しい値段": new, "送り方": "FedEx" if kind == "FX" else "Economy無料+Expedited$%.2f" % EXP, "ポリシー": "%s→%s" % (pid, nid)}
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
            dom = re.findall(r"<ShippingServiceOptions>.*?<ShippingService>([^<]*)</ShippingService>", x, flags=re.S)
            if live_p is None or abs(live_p - new) > 0.005:
                raise RuntimeError("出品の値段が $%s のまま" % live_p)
            want = [cd["econ"], cd["exp"]] if kind == "SP" else [cd["fedex"]]
            if not all(w in dom for w in want):
                raise RuntimeError("出品のアメリカの便がちがう（%s）" % dom)
            if abs(new - old) > 0.005:
                r["売値(ドル)"] = "%.2f" % new
                r["最後に値段を変えた日時"] = jst()
            r["メモ"] = ((r.get("メモ") or "") + " アメリカ%s（12/19）%s" % ("FedEx" if kind == "FX" else "Economy無料+Expedited", jst()[5:16])).strip()
            if sku in rec["品"]:
                rec["品"][sku] = dict(rec["品"][sku], **{"送料_ドル": 0, "アメリカの送り方": kind})
            else:
                rec["品"][sku] = {"送料_ドル": 0, "アメリカの送り方": kind, "時刻": jst()}   # ship_split が $5.99 に分け直さない印
            save_json(P, rec)
            ec["品"][sku] = {"送り方": kind, "前の売値": old, "新しい売値": new, "時刻": jst(), "ポリシー": nid}
            save_json(PE, ec)
            item["結果"] = "✓"
        except (EbayError, RuntimeError) as e:
            item = {"SKU": sku, "結果": "✗ " + (err_text(e) if isinstance(e, EbayError) else str(e))[:400]}
        out["結果"].append(item)
    if not DRY and any(x.get("結果") == "✓" for x in out["結果"]):
        save_ledger(rows, ["売値(ドル)", "最後に値段を変えた日時", "メモ"], "アメリカの送り方")
    save_json(PE, ec)
    save_json(os.path.join(ROOT, "data", "判定", "アメリカの送り方_結果.json"), out)
    ok = sum(1 for x in out["結果"] if x.get("結果") == "✓")
    ng = sum(1 for x in out["結果"] if str(x.get("結果", "")).startswith("✗"))
    msg = "【アメリカの送り方】%s %s %d品（成功 %d・失敗 %d）" % (jst(), "ドライラン" if DRY else "本番", len(out["結果"]), ok, ng)
    print(msg)
    for x in out["結果"]:
        print(x)
    if out["結果"]:
        notify(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
