"""配送ポリシーを使っていない古い形の出品を、ほかの出品と同じビジネスポリシーにそろえる。
12/04 15:08 オーナー「はい」。対象は POLICY_FIX_SKU（カンマ区切り）。
- 配送：327189638011（発送3日・アメリカへ SpeedPAK 送料無料）。支払い・返品は、そのポリシーを使っているほかの出品と同じ ID。
- 出品ごとの送料の上書き（shippingCostOverrides）は外す。値段・値下げ交渉・説明などはそのまま。
- PUT のあと読み直して、配送ポリシーが変わったかを確かめる。結果：data/判定/配送ポリシーのそろえ.json"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, save_json, read_ledger, notify

FP = "327189638011"
CL = {"Content-Language": "en-US"}
eb = Ebay()
led = {r["SKU"]: r for r in read_ledger()}
skus = [s for s in os.environ.get("POLICY_FIX_SKU", "").split(",") if s]
# 支払い・返品の ID を、配送 327189638011 を使っている出品から取る
pay = ret = None
for r in led.values():
    if r.get("状態") == "出品中" and r.get("offerId") and r["SKU"] not in skus:
        try:
            _, o = eb.call("GET", "/sell/inventory/v1/offer/" + r["offerId"])
        except EbayError:
            continue
        lp = o.get("listingPolicies") or {}
        if str(lp.get("fulfillmentPolicyId")) == FP and lp.get("paymentPolicyId") and lp.get("returnPolicyId"):
            pay, ret = lp["paymentPolicyId"], lp["returnPolicyId"]
            break
out = {"時刻": jst(), "支払い": pay, "返品": ret, "そろえた": [], "失敗": []}
if not (pay and ret):
    out["失敗"].append({"SKU": "-", "エラー": "支払い・返品のポリシーIDが見つからない"})
for s in (skus if pay and ret else []):
    r = led.get(s) or {}
    try:
        _, o = eb.call("GET", "/sell/inventory/v1/offer/" + r["offerId"])
        lp = o.get("listingPolicies") or {}
        lp.pop("shippingCostOverrides", None)
        lp.update({"fulfillmentPolicyId": FP, "paymentPolicyId": pay, "returnPolicyId": ret})
        o["listingPolicies"] = lp
        for k in ("offerId", "status", "listing"):
            o.pop(k, None)
        eb.call("PUT", "/sell/inventory/v1/offer/" + r["offerId"], o, headers=CL)
        _, chk = eb.call("GET", "/sell/inventory/v1/offer/" + r["offerId"])
        if str((chk.get("listingPolicies") or {}).get("fulfillmentPolicyId")) != FP:
            raise EbayError(0, {"raw": "読み直したら配送ポリシーが変わっていない"})
        out["そろえた"].append(s)
    except EbayError as e:
        out["失敗"].append({"SKU": s, "エラー": err_text(e)[:500]})
save_json(os.path.join(ROOT, "data", "判定", "配送ポリシーのそろえ.json"), out)
msg = "【配送ポリシーのそろえ】%s そろえた %d品・失敗 %d品" % (jst(), len(out["そろえた"]), len(out["失敗"]))
print(msg, out["失敗"][:3])
notify(msg)
