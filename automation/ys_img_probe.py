"""Yahoo!ショッピングの写真の大きさを、アドレスの大きさの文字（/i/n/・/i/l/・/i/g/ …）ごとに比べる（読むだけ・12/19 17:35 オーナー「写真のサイズが小さい理由は？」）"""
import io, os, re, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, jst, save_json
from PIL import Image
from stock_watch import fetch
eb = Ebay()
out = {"時刻": jst()}
it = eb.inventory_item("GFG-014691")
cur = (it.get("product") or {}).get("imageUrls") or []
def size(u):
    try:
        b = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=25).read()
        return Image.open(io.BytesIO(b)).size
    except Exception as e:
        return str(e)[:60]
out["eBay"] = [(u[:120], size(u)) for u in cur[:3]]
code, html = fetch("https://store.shopping.yahoo.co.jp/wondergoo/657320260408105.html")
ids = list(dict.fromkeys(re.findall(r"https://item-shopping\.c\.yimg\.jp/i/[a-z]/(wondergoo_657320260408105[_0-9a-z]*)", html or "")))
out["写真のID"] = ids
out["大きさ"] = {}
for k in "abcdefghijklmnopqrstuvwxyz":
    if ids:
        out["大きさ"][k] = size("https://item-shopping.c.yimg.jp/i/%s/%s" % (k, ids[0]))
out["ページの大きい写真"] = list(dict.fromkeys(re.findall(r"https://[^\"'\s]*yimg\.jp/[^\"'\s]*wondergoo[^\"'\s]*", html or "")))[:20]
save_json(os.path.join(ROOT, "data", "店の下調べ", "Yahooショッピングの写真の大きさ.json"), out)
print(out["大きさ"], out["eBay"])
