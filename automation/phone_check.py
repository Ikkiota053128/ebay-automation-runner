"""12/14 09:49 オーナー「ガラケーもいれて」を入れる下調べ（読むだけ・eBay は変えない）。
カテゴリの提案・必ず入れる項目・型番ごとの即決の件数と値段の真ん中を data/判定/ガラケーの下調べ.json に書く。"""
import json, os, statistics, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, save_json

eb = Ebay()
out = {"時刻": jst(), "カテゴリ": [], "型番": []}
_, s = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_category_suggestions?q=" + urllib.parse.quote("Kyocera DIGNO Keitai KY-42C flip phone unlocked"))
for c in (s or {}).get("categorySuggestions", [])[:5]:
    cat = c["category"]
    d = {"番号": cat["categoryId"], "名前": cat["categoryName"],
         "上の階層": " > ".join(a["categoryName"] for a in reversed(c.get("categoryTreeNodeAncestors") or []))}
    try:
        _, a = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_item_aspects_for_category?category_id=" + cat["categoryId"])
        asp = (a or {}).get("aspects") or []
        d["必ず入れる項目"] = {x["localizedAspectName"]: [v["localizedValue"] for v in (x.get("aspectValues") or [])][:25]
                         for x in asp if (x.get("aspectConstraint") or {}).get("aspectRequired")}
        d["よく使う項目"] = [x["localizedAspectName"] for x in asp if (x.get("aspectConstraint") or {}).get("aspectUsage") == "RECOMMENDED"][:15]
    except EbayError as e:
        d["エラー"] = err_text(e)[:200]
    out["カテゴリ"].append(d)
for m in ["KY-42C", "601SH", "KY-41B", "SH-02L", "KYF42", "KYF41", "SH-01J", "SH-02K", "KYF39", "F-01J", "P-01J", "N-01J", "KYV44", "SHF34", "602SH", "SH-03L", "KY-42C"]:
    try:
        _, r = eb.call("GET", "/buy/browse/v1/item_summary/search?limit=50&filter=" + urllib.parse.quote("buyingOptions:{FIXED_PRICE}")
                       + "&q=" + urllib.parse.quote(m + " flip phone"))
        items = [i for i in (r or {}).get("itemSummaries", []) if m.replace("-", "").lower() in i.get("title", "").replace("-", "").lower()
                 and not any(w in i.get("title", "").lower() for w in ("case", "cover", "battery", "charger", "film", "screen protector", "lot of", "parts", "cradle"))]
        pr = [float(i["price"]["value"]) for i in items if i.get("price")]
        out["型番"].append({"型番": m, "件数": len(items), "真ん中$": round(statistics.median(pr), 2) if pr else None,
                          "日本から": sum(1 for i in items if (i.get("itemLocation") or {}).get("country") == "JP"),
                          "カテゴリ": sorted({c2["categoryId"] for i in items for c2 in i.get("categories", [])[:1]})[:5],
                          "例": [i["title"] for i in items[:3]]})
    except EbayError as e:
        out["型番"].append({"型番": m, "エラー": err_text(e)[:200]})
save_json(os.path.join(ROOT, "data", "判定", "ガラケーの下調べ.json"), out)
print(json.dumps(out, ensure_ascii=False, indent=1)[:4000])
