"""フィギュアのカテゴリの名前と必ず入れる項目を調べるだけ（12/14 18:38 オーナー「フィギュアOK」）。結果は data/判定/フィギュアのカテゴリ.json"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, save_json
eb = Ebay()
out = {"時刻": jst(), "カテゴリ": []}
for cid in ["261068", "261055", "69528", "158666"]:
    d = {"番号": cid}
    try:
        _, s = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_category_subtree?category_id=" + cid)
        d["名前"] = ((s or {}).get("categorySubtreeNode") or {}).get("category", {}).get("categoryName")
        _, a = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_item_aspects_for_category?category_id=" + cid)
        asp = (a or {}).get("aspects") or []
        d["必ず入れる項目"] = {x["localizedAspectName"]: [v["localizedValue"] for v in (x.get("aspectValues") or [])][:12]
                         for x in asp if (x.get("aspectConstraint") or {}).get("aspectRequired")}
        d["よく使う項目"] = [x["localizedAspectName"] for x in asp if (x.get("aspectConstraint") or {}).get("aspectUsage") == "RECOMMENDED"][:15]
        _, m = eb.call("GET", "/sell/metadata/v1/marketplace/EBAY_US/get_item_condition_policies?filter=" + "categoryIds:%7B" + cid + "%7D")
        d["状態"] = [c.get("conditionId") for p in (m or {}).get("itemConditionPolicies", []) for c in p.get("itemConditions", [])]
    except EbayError as e:
        d["エラー"] = err_text(e)[:200]
    out["カテゴリ"].append(d)
save_json(os.path.join(ROOT, "data", "判定", "フィギュアのカテゴリ.json"), out)
import json; print(json.dumps(out, ensure_ascii=False, indent=1))
