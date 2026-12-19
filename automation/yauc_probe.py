"""ヤフオクの検索ページの作りを読む（読むだけ・12/19 13:12 の下調べ・その3）"""
import json, os, re, sys, urllib.parse
sys.path.insert(0, os.path.dirname(__file__))
from flea_sweep import Polite, YAUC
from common import ROOT, save_json
out = {}
P = Polite(4, YAUC)
code, h = P.get("/search/search?p=" + urllib.parse.quote("ねんどろいど") + "&s1=new&o1=d&fixed=1")
h = h or ""
out["code"] = code; out["長さ"] = len(h)
out["scripts"] = [(m.group(1)[:80], len(m.group(2))) for m in re.finditer(r"<script([^>]*)>(.*?)</script>", h, flags=re.S)][:40]
nd = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', h, flags=re.S)
if nd:
    d = json.loads(nd.group(1))
    def walk(o, path, acc):
        if isinstance(o, dict):
            for k, v in o.items(): walk(v, path + "/" + k, acc)
        elif isinstance(o, list):
            if o and isinstance(o[0], dict) and len(o) >= 5: acc.append((path, len(o), sorted(o[0].keys())[:40], json.dumps(o[0], ensure_ascii=False)[:1500]))
            for i, v in enumerate(o[:1]): walk(v, path + "[0]", acc)
    acc = []; walk(d, "", acc); out["NEXT_DATA のリスト"] = acc[:10]
i = h.find("productID")
out["productID のまわり"] = h[max(0, i - 300): i + 1500] if i >= 0 else ""
out["auction のリンクの数"] = len(set(re.findall(r"/jp/auction/([a-z]?\d+)", h)))
save_json(os.path.join(ROOT, "data", "判定", "ヤフオクの下調べ.json"), out)
print("ok")
