"""個人の1点物（メルカリ・ラクマ・Yahoo!フリマ・ヤフオク）の発送日数を10営業日にする。
12/07 22:44 オーナー「フリマ発送期限が短過ぎて、間に合わないからもっと余裕を持たせた設定に変えて！」→ 22:45「やっぱり発送10日にして！」・「出品中の品も全部変える」。
①発送10日のポリシー（data/判定/発送10日のポリシー.json の id）を、今の 327189638011（送る国・アメリカは SpeedPAK・ほかの国は FedEx）と同じ中身で発送10日にそろえる（PUT・読み直し）。
②出品中のフリマの品のオファーを、配送ポリシー＝発送10日・説明文の「3 business days」→「10 business days」にする（PUT・読み直し）。
HF_LIVE=1 で本番。HF_LIMIT 件まで（はじめは20）。結果：data/判定/発送10日の切りかえ.json"""
import copy, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, save_json, load_json, read_ledger, notify

FLEA = re.compile(r"jp\.mercari\.com|fril\.jp|paypayfleamarket\.yahoo\.co\.jp|auctions\.yahoo\.co\.jp|page\.auctions\.yahoo")
MAIN = "327189638011"
CL = {"Content-Language": "en-US"}
live = os.environ.get("HF_LIVE") == "1"
limit = int(os.environ.get("HF_LIMIT") or 20)
eb = Ebay()
pinfo = load_json(os.path.join(ROOT, "data", "判定", "発送10日のポリシー.json"), {})
P10 = str(pinfo.get("id") or "")
RP = os.path.join(ROOT, "data", "判定", "発送10日の切りかえ.json")
res = load_json(RP, {"済み": {}})
out = {"時刻": jst(), "本番": live, "ポリシー": {}, "直した": [], "予定": [], "失敗": []}

ALL = os.environ.get("HF_ALL") == "1"
# 12/07 22:47 オーナー「全て設定変えて！早めに！楽天市場、Yahooショッピングも！」（HF_ALL=1）：
# 本体のポリシー 327189638011 も発送10日にして、出品中の全部の品（店・楽天・Yahoo!ショッピングも）を切りかえる
try:
    if False and ALL and live:   # 本体を10日にすると発送10日のポリシーと同じ中身になり、eBay が重複として断る（20400）。全部の品を発送10日のポリシーに付けかえる
        _, m0 = eb.call("GET", "/sell/account/v1/fulfillment_policy/" + MAIN)
        if (m0.get("handlingTime") or {}).get("value") != 10:
            mb = copy.deepcopy(m0)
            for k in ("fulfillmentPolicyId", "warnings"):
                mb.pop(k, None)
            mb["handlingTime"] = {"value": 10, "unit": "DAY"}
            eb.call("PUT", "/sell/account/v1/fulfillment_policy/" + MAIN, mb)
            _, m1 = eb.call("GET", "/sell/account/v1/fulfillment_policy/" + MAIN)
            if (m1.get("handlingTime") or {}).get("value") != 10:
                raise EbayError(0, {"raw": "読み直したら本体のポリシーが発送10日になっていない"})
        out["本体のポリシー"] = "発送10日"
except EbayError as e:
    out["失敗"].append({"SKU": "本体のポリシー", "エラー": err_text(e)[:600]})
    save_json(RP, dict(res, 最後=out))
    print("本体のポリシーを直せなかった", out["失敗"])
    sys.exit(1)
# ① 発送10日のポリシーを今の本体のポリシーにそろえる
try:
    _, src = eb.call("GET", "/sell/account/v1/fulfillment_policy/" + MAIN)
    _, cur = eb.call("GET", "/sell/account/v1/fulfillment_policy/" + P10)
    body = copy.deepcopy(src)
    for k in ("fulfillmentPolicyId", "warnings"):
        body.pop(k, None)
    body["name"] = cur.get("name") or "GitHub FedEx 10days"
    body["description"] = "Handling 10 business days (flea market / Off-Mall / Treasure). Copy of %s." % MAIN
    body["handlingTime"] = {"value": 10, "unit": "DAY"}
    same = json.dumps(cur.get("shipToLocations"), sort_keys=True) == json.dumps(src.get("shipToLocations"), sort_keys=True) and \
        [o.get("shippingServices") for o in cur.get("shippingOptions", [])] == [o.get("shippingServices") for o in src.get("shippingOptions", [])] and \
        (cur.get("handlingTime") or {}).get("value") == 10
    out["ポリシー"] = {"id": P10, "そろっていた": same}
    if not same and live:
        eb.call("PUT", "/sell/account/v1/fulfillment_policy/" + P10, body)
        _, chk = eb.call("GET", "/sell/account/v1/fulfillment_policy/" + P10)
        if (chk.get("handlingTime") or {}).get("value") != 10 or \
                json.dumps(chk.get("shipToLocations"), sort_keys=True) != json.dumps(src.get("shipToLocations"), sort_keys=True):
            raise EbayError(0, {"raw": "読み直したら発送10日のポリシーがそろっていない"})
        out["ポリシー"]["そろえた"] = True
except EbayError as e:
    out["失敗"].append({"SKU": "ポリシー", "エラー": err_text(e)[:600]})
    save_json(RP, dict(res, 最後=out))
    print("ポリシーを直せなかった", out["失敗"])
    sys.exit(1)

# ② 出品中のフリマの品
rows = [r for r in read_ledger() if r.get("状態") == "出品中" and r.get("offerId") and (ALL or FLEA.search(r.get("仕入元URL", "")))
        and not res["済み"].get(r["SKU"]) and not r["SKU"].startswith("STK-")]
out["対象_残り"] = len(rows)
for r in rows[:limit]:
    s = r["SKU"]
    try:
        _, o = eb.call("GET", "/sell/inventory/v1/offer/" + r["offerId"])
        lp = o.get("listingPolicies") or {}
        d0 = o.get("listingDescription") or ""
        d1 = re.sub(r"(?<!\d)3(\s*(?:<[^>]+>\s*)*business days)", r"10\1", d0)
        if str(lp.get("fulfillmentPolicyId")) == P10 and d1 == d0:
            res["済み"][s] = jst()
            continue
        plan = {"SKU": s, "出品ID": r.get("eBayの出品ID"), "前のポリシー": lp.get("fulfillmentPolicyId"), "説明を直す": d1 != d0}
        if not live:
            out["予定"].append(plan)
            continue
        lp["fulfillmentPolicyId"] = P10
        # 値下げ交渉の「自動で受ける値段」が売値以上だと eBay が断る（25002）。その値段だけ外す（毎日の offer_terms が教科書の式で付け直す）
        _bt = lp.get("bestOfferTerms") or {}
        _pr = float(((o.get("pricingSummary") or {}).get("price") or {}).get("value") or 0)
        if _bt.get("autoAcceptPrice") and float(_bt["autoAcceptPrice"].get("value") or 0) >= _pr:
            _bt.pop("autoAcceptPrice", None)
        if _bt.get("autoDeclinePrice") and float(_bt["autoDeclinePrice"].get("value") or 0) >= _pr:
            _bt.pop("autoDeclinePrice", None)
        lp.pop("shippingCostOverrides", None)
        o["listingPolicies"] = lp
        o["listingDescription"] = d1
        for k in ("offerId", "status", "listing"):
            o.pop(k, None)
        eb.call("PUT", "/sell/inventory/v1/offer/" + r["offerId"], o, headers=CL)
        _, chk = eb.call("GET", "/sell/inventory/v1/offer/" + r["offerId"])
        if str((chk.get("listingPolicies") or {}).get("fulfillmentPolicyId")) != P10:
            raise EbayError(0, {"raw": "読み直したら配送ポリシーが変わっていない"})
        res["済み"][s] = jst()
        out["直した"].append(plan)
    except EbayError as e:
        out["失敗"].append({"SKU": s, "エラー": err_text(e)[:500]})
save_json(RP, dict(res, 最後=out))
msg = "【発送10日の切りかえ】%s %s 直した %d品・予定 %d品・失敗 %d品・残り %d品" % (
    jst(), "本番" if live else "ドライラン", len(out["直した"]), len(out["予定"]), len(out["失敗"]), max(0, len(rows) - limit))
print(msg, out["失敗"][:3])
if live:
    notify(msg)
