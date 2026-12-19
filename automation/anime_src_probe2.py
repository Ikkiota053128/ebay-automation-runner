"""オフモール・トレファクの商品ページの写真の場所を見る（読むだけ）"""
import os, re, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, jst, save_json
from stock_watch import fetch, judge
out = {"時刻": jst()}
c, h = fetch("https://netmall.hardoff.co.jp/cate/000100090006/"); time.sleep(4)
ids = list(dict.fromkeys(re.findall(r"netmall\.hardoff\.co\.jp/product/(\d+)/", h or "")))[:2]
for pid in ids:
    c, p = fetch("https://netmall.hardoff.co.jp/product/%s/" % pid); time.sleep(4)
    out["オフモール_" + pid] = {"在庫": judge(c, p), "imageflux": list(dict.fromkeys(re.findall(r"https://[a-z0-9\-]+\.imageflux\.jp/[^\"'\s)]+", p or "")))[:40],
                               "名前": (re.search(r"<title>([\s\S]*?)</title>", p or "") or [None, ""])[1][:120], "送料": re.findall(r"送料[^<]{0,30}", p or "")[:5]}
c, h = fetch("https://ec.treasure-f.com/search?q=%E3%81%AD%E3%82%93%E3%81%A9%E3%82%8D%E3%81%84%E3%81%A9&order=newarrival&number=90&step=1"); time.sleep(4)
parts = (h or "").split('<li class="pj-search_item">')[1:3]
out["トレファク一覧の見本"] = parts[0][:2500] if parts else ""
iid = re.findall(r'href="/item/(\d+)"', h or "")[:1]
if iid:
    c, p = fetch("https://ec.treasure-f.com/item/%s" % iid[0]); time.sleep(4)
    out["トレファク商品"] = {"id": iid[0], "在庫": judge(c, p), "写真": list(dict.fromkeys(re.findall(r'/images/[^"\']+', p or "")))[:40],
                         "名前": (re.search(r"<title>([\s\S]*?)</title>", p or "") or [None, ""])[1][:120], "送料": re.findall(r"送料[^<]{0,40}", p or "")[:5]}
save_json(os.path.join(ROOT, "data", "店の下調べ", "アニメの仕入れ先の試し2.json"), out)
print("ok")
