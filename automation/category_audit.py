"""出品中の品のカテゴリの点検（読むだけ）。12/05 13:56 オーナー「商品詳細本当にこれが全て？」（Fujifilm A345 が工具のカテゴリに出ていた）。
- 台帳の出品中の品（offerId あり）のオファーを読み、カテゴリと、そのカテゴリの上の段（Taxonomy）を出す。
- 種類.json に決めてあるカテゴリかどうか、上の段が店の商品（カメラ・時計・楽器・釣り・家電）かどうかで分ける。
- 結果：data/判定/カテゴリの点検.json"""
import os, sys, json, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, read_ledger, save_json, load_json
eb = Ebay()
kinds = load_json(os.path.join(ROOT, "data", "判定", "種類.json"), {})
rows = [r for r in read_ledger() if r.get("状態") == "出品中" and r.get("offerId") and not r["SKU"].startswith("STK-")]
OK_TOP = ("Cameras & Photo", "Jewelry & Watches", "Musical Instruments & Gear", "Sporting Goods", "Consumer Electronics", "Video Games & Consoles", "Cell Phones & Accessories", "Computers/Tablets & Networking")
anc = {}
def ancestors(cid):
    if cid in anc:
        return anc[cid]
    try:
        _, j = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_category_subtree?category_id=%s" % cid)
        n = (j or {}).get("categorySubtreeNode") or {}
        path = [a.get("categoryName") for a in reversed(n.get("ancestors") or [])] + [(n.get("category") or {}).get("categoryName")]
    except EbayError as e:
        path = ["?" + err_text(e)[:60]]
    anc[cid] = path
    return path
out = {"時刻": jst(), "出品中": len(rows), "カテゴリ別": {}, "店に合わない": [], "決めていないカテゴリ": []}
cnt = collections.Counter()
for r in rows:
    try:
        o = eb.call("GET", "/sell/inventory/v1/offer/%s" % r["offerId"])[1] or {}
    except EbayError as e:
        out["店に合わない"].append({"SKU": r["SKU"], "エラー": err_text(e)[:120]})
        continue
    cid = str(o.get("categoryId") or "")
    path = ancestors(cid)
    cnt[cid + " " + " > ".join(p for p in path if p)] += 1
    top = path[0] if path else ""
    item = {"SKU": r["SKU"], "カテゴリ": cid, "道": " > ".join(p for p in path if p), "タイトル": r.get("タイトル", "")[:70], "売値": r.get("売値(ドル)")}
    if not any(top.startswith(t) for t in OK_TOP):
        out["店に合わない"].append(item)
    elif cid not in kinds:
        out["決めていないカテゴリ"].append(item)
out["カテゴリ別"] = dict(cnt.most_common())
save_json(os.path.join(ROOT, "data", "判定", "カテゴリの点検.json"), out)
print(json.dumps({"出品中": len(rows), "店に合わない": len(out["店に合わない"]), "決めていないカテゴリ": len(out["決めていないカテゴリ"])}, ensure_ascii=False))
