"""ヤフオクの商品ページの作りを読む（読むだけ・12/19 13:12 の下調べ・その4）"""
import json, os, re, sys, urllib.parse
sys.path.insert(0, os.path.dirname(__file__))
from flea_sweep import Polite, YAUC
from common import ROOT, save_json
out = {}
P = Polite(4, YAUC)
code, h = P.get("/search/search?p=" + urllib.parse.quote("ねんどろいど") + "&s1=new&o1=d&fixed=1")
nd = json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', h, flags=re.S).group(1))
its = nd["props"]["pageProps"]["initialState"]["search"]["items"]["listing"]["items"]
out["品の項目"] = sorted(its[0].keys())
out["固定の数"] = sum(1 for x in its if x.get("isFixedPrice")); out["フリマの数"] = sum(1 for x in its if x.get("isFleamarketItem")); out["全部"] = len(its)
aid = [x["auctionId"] for x in its if x.get("isFixedPrice") and not x.get("isFleamarketItem")][0]
out["例の品"] = {k: its[[x["auctionId"] for x in its].index(aid)].get(k) for k in ("title", "auctionId", "price", "buyNowPrice", "bidCount", "isFixedPrice", "isFreeShipping")}
code, h = P.get("/jp/auction/" + aid)
out["商品ページ"] = code
nd2 = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', h or "", flags=re.S)
if nd2:
    d = json.loads(nd2.group(1))
    def find(o, path, acc):
        if isinstance(o, dict):
            for k, v in o.items():
                if k.lower() in ("img", "images", "imageurls", "image", "description", "isfixedprice", "status", "isclosed", "buttons", "bidorbuy", "condition", "itemcondition"):
                    acc.append((path + "/" + k, json.dumps(v, ensure_ascii=False)[:600]))
                find(v, path + "/" + k, acc)
        elif isinstance(o, list):
            for v in o[:2]: find(v, path + "[]", acc)
    acc = []; find(d, "", acc); out["商品ページの項目"] = acc[:40]
t = re.sub(r"<[^>]+>", " ", h or "")
out["文字"] = {w: (w in t) for w in ("購入手続きへ", "今すぐ落札", "入札する", "定額", "即決", "終了", "このオークションは終了")}
save_json(os.path.join(ROOT, "data", "判定", "ヤフオクの下調べ.json"), out)
print("ok")
