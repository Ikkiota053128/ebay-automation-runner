"""カテゴリごとの項目（Item specifics）の欄の数（読むだけ）。12/05 20:33 オーナー「商品詳細うめる場所何か所ある？数字で出して」
- 出品中の品のカテゴリごとに、eBay が用意している欄の数（Taxonomy getItemAspectsForCategory）と、NA を入れられる欄の数を数える。
- 結果：data/判定/欄の数.json"""
import os, sys, json, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, save_json, load_json
eb = Ebay()
au = load_json(os.path.join(ROOT, "data", "判定", "カテゴリの点検.json"), {})
cats = collections.Counter()
names = {}
for x in au.get("店に合わない", []) + au.get("決めていないカテゴリ", []):
    if x.get("カテゴリ"):
        cats[x["カテゴリ"]] += 1
        names[x["カテゴリ"]] = x.get("道", "")
out = {"時刻": jst(), "カテゴリ": []}
for c, n in cats.most_common():
    try:
        _, j = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_item_aspects_for_category?category_id=%s" % c)
    except EbayError as e:
        out["カテゴリ"].append({"カテゴリ": c, "名前": names[c], "品数": n, "エラー": err_text(e)[:100]})
        continue
    asp = (j or {}).get("aspects") or []
    tot = len(asp)
    req = sum(1 for a in asp if (a.get("aspectConstraint") or {}).get("aspectRequired"))
    na = 0
    for a in asp:
        ac = a.get("aspectConstraint") or {}
        vals = [v.get("localizedValue", "").lower() for v in a.get("aspectValues") or []]
        if ac.get("aspectMode") != "SELECTION_ONLY" or any(v in ("does not apply", "n/a", "na", "not applicable") for v in vals):
            na += 1
    out["カテゴリ"].append({"カテゴリ": c, "名前": names[c], "品数": n, "欄の数": tot, "必ず入れる欄": req, "NAを入れられる欄": na,
                         "欄": [a.get("localizedAspectName") for a in asp]})
save_json(os.path.join(ROOT, "data", "判定", "欄の数.json"), out)
print(len(out["カテゴリ"]))
