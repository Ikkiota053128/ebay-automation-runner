"""出品のときに写真を補正したかの点検（読むだけ）。12/11 08:16 オーナー「出品の際全ての写真補正はしてる？」
直近3日に出した品の Inventory の写真のアドレスを見る：eBay に上げた写真（i.ebayimg.com）＝補正して上げた／仕入れ先のアドレス＝補正していない"""
import collections, datetime as dt, json, os, sys, urllib.parse
sys.path.insert(0, os.path.dirname(__file__))
from common import ROOT, Ebay, now, read_ledger, save_json
eb = Ebay()
today = now().date()
# 12/14 21:34 オーナー「明るさ補正してる？全ての出品　確認して！」：BC_ALL=1 で出品中の全部の品を見る
if os.environ.get("BC_ALL"):
    rows = [r for r in read_ledger() if r.get("状態") == "出品中" and r.get("offerId")]
else:
    rows = [r for r in read_ledger() if r.get("出品日") and r["出品日"] >= (today - dt.timedelta(days=3)).isoformat() and r.get("offerId")]
out, c = [], collections.Counter()
for r in rows:
    try:
        _, j = eb.call("GET", "/sell/inventory/v1/inventory_item/" + urllib.parse.quote(r["SKU"], safe=""))
        urls = (j.get("product") or {}).get("imageUrls") or []
    except Exception as e:
        out.append({"SKU": r["SKU"], "読めない": type(e).__name__}); c["読めない"] += 1; continue
    up = sum(1 for u in urls if "ebayimg.com" in u)
    k = "全部補正" if urls and up == len(urls) else ("補正なし" if up == 0 else "一部だけ")
    c[k] += 1
    out.append({"SKU": r["SKU"], "出品日": r["出品日"], "写真": len(urls), "eBayに上げた": up, "結果": k, "仕入れ先": (r.get("仕入元URL") or "")[:40]})
save_json(os.path.join(ROOT, "data", "判定", "写真の補正の点検.json"), {"時刻": now().strftime("%Y-%m-%d %H:%M JST"), "数": dict(c), "品": out})
print("【写真の補正の点検】", len(rows), "品", dict(c))
for o in out:
    if o.get("結果") != "全部補正":
        print(o)
