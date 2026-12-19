"""ヤフオクの検索ページの項目を読む（読むだけ・12/19 13:12 の下調べ・その2：HTML の品の札）"""
import json, os, re, sys, urllib.parse
sys.path.insert(0, os.path.dirname(__file__))
from flea_sweep import Polite, YAUC
from common import ROOT, save_json
out = {}
P = Polite(4, YAUC)
for kw in ["ねんどろいど"]:
    for extra in ["", "&fixed=1", "&fixed=2"]:
        code, h = P.get("/search/search?p=" + urllib.parse.quote(kw) + "&s1=new&o1=d" + extra)
        h = h or ""
        tags = re.findall(r"<a [^>]*data-auction-id[^>]*>", h)
        attrs = sorted(set(re.findall(r'(data-[a-z\-]+)=', " ".join(tags[:5]))))
        lis = re.findall(r'<li class="Product".*?</li>\s*(?=<li class="Product"|</ul>)', h, flags=re.S)
        out[kw + extra] = {"code": code, "札": len(tags), "札の項目": attrs, "札の例": tags[:4],
                           "品の数": len(lis), "品の例": [re.sub(r"\s+", " ", x)[:2500] for x in lis[:2]],
                           "即決の文字": len(re.findall("即決", h)), "入札の文字": len(re.findall("入札", h))}
save_json(os.path.join(ROOT, "data", "判定", "ヤフオクの下調べ.json"), out)
print("ok")
