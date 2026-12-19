"""ヤフオクの検索ページの項目を読む（読むだけ・12/19 13:12 オーナー「Yahooオークションも仕入れ先に入れて！即購入だけ」の下調べ）"""
import json, os, re, sys, urllib.parse
sys.path.insert(0, os.path.dirname(__file__))
from flea_sweep import Polite, YAUC
from common import ROOT, save_json
out = {}
P = Polite(4, YAUC)
for kw in ["一番くじ ジョジョ", "ねんどろいど"]:
    for extra in ["", "&fixed=1", "&fixed=3"]:
        code, h = P.get("/search/search?p=" + urllib.parse.quote(kw) + "&s1=new&o1=d" + extra)
        m = re.search(r"var pageData = (\{.*?\});</script>", h or "", flags=re.S)
        r = {"code": code, "pageData": bool(m)}
        if m:
            d = json.loads(m.group(1)); its = d.get("items", [])
            r["件数"] = len(its); r["keys"] = sorted(its[0].keys()) if its else []
            r["例"] = [{k: x.get(k) for k in x if k not in ("productName",)} for x in its[:4]]
            r["価格=即決"] = sum(1 for x in its if x.get("winPrice") and float(x.get("price") or 0) == float(x.get("winPrice") or 0))
            r["即決あり"] = sum(1 for x in its if float(x.get("winPrice") or 0) > 0)
        out[kw + extra] = r
save_json(os.path.join(ROOT, "data", "判定", "ヤフオクの下調べ.json"), out)
print("ok")
