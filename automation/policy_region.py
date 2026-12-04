"""配送ポリシーの送る国を足す（外す国の一覧から消す）。12/04 19:02 オーナー「足して」：ドイツ・イタリア・スペイン。
- 対象：327189638011。GET → regionExcluded から DE・IT・ES を消す → PUT → 読み直して確かめる。
- 結果：data/判定/送る国の追加.json"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import Ebay, EbayError, err_text, jst, save_json, ROOT
PID = "327189638011"
ADD = [x.strip() for x in os.environ.get("ADD_COUNTRIES", "DE,IT,ES").split(",") if x.strip()]
INTL = os.environ.get("INTL_SERVICE", "").strip()   # 12/04 19:24 オーナー「アメリカはそのままでほかのくにはFDXはっそうにして！」
NEW_EX = [x.strip() for x in os.environ.get("EXCLUDE_ADD", "").split(",") if x.strip()]   # 地域を外したあと、その中で送らない国を1つずつ外す
eb = Ebay()
out = {"時刻": jst(), "ポリシー": PID, "足す": ADD}
try:
    _, fp = eb.call("GET", "/sell/account/v1/fulfillment_policy/" + PID)
    stl = fp.get("shipToLocations") or {}
    ex = stl.get("regionExcluded") or []
    out["前の外す数"] = len(ex)
    keep = [x for x in ex if x.get("regionName") not in ADD]
    have = {x.get("regionName") for x in keep}
    keep += [{"regionName": c, "regionType": "COUNTRY"} for c in NEW_EX if c not in have]
    stl["regionExcluded"] = keep
    fp["shipToLocations"] = stl
    if INTL:
        for o in fp.get("shippingOptions") or []:
            if o.get("optionType") == "INTERNATIONAL":
                for sv in o.get("shippingServices") or []:
                    out.setdefault("前の国際の便", []).append(sv.get("shippingServiceCode"))
                    sv["shippingServiceCode"] = INTL
                    sv.pop("shippingCarrierCode", None)
    for k in ("fulfillmentPolicyId", "warnings"):
        fp.pop(k, None)
    eb.call("PUT", "/sell/account/v1/fulfillment_policy/" + PID, fp)
    _, fp2 = eb.call("GET", "/sell/account/v1/fulfillment_policy/" + PID)
    ex2 = [x.get("regionName") for x in (fp2.get("shipToLocations") or {}).get("regionExcluded") or []]
    out["後の外す数"] = len(ex2)
    out["まだ外れている"] = [c for c in ADD if c in ex2]
    _sv = [(o.get("optionType"), sv.get("shippingServiceCode")) for o in fp2.get("shippingOptions") or [] for sv in o.get("shippingServices") or []]
    out["後の便"] = _sv
    if INTL and not all(c == INTL for t, c in _sv if t == "INTERNATIONAL"):
        out.setdefault("まだ外れている", []).append("国際の便が変わっていない")
    out["外せていない国"] = [c for c in NEW_EX if c not in ex2]
    out["US外し"] = any(c in ex2 for c in ("US", "United States"))
    out["結果"] = "成功" if not out["まだ外れている"] and not out["US外し"] and not out["外せていない国"] else "確かめが合わない"
except EbayError as e:
    out["結果"] = "失敗"; out["エラー"] = err_text(e)
save_json(os.path.join(ROOT, "data", "判定", "送る国の追加.json"), out)
print(json.dumps(out, ensure_ascii=False))
sys.exit(0 if out["結果"] == "成功" else 1)
