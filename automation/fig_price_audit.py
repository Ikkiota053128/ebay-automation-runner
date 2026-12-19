"""最安値チェックの点検（読むだけ・12/19 16:13 オーナー「私のショップの最安値チェックは当たっている?」）。
出品中のフィギュアごとに、①ふだんの見方（fig_reprice.comps_now：関連の高い順の100品から同じ品を選ぶ）と、
②同じ言葉で「安い順（sort=price）」に200品読んで同じ品を選んだ最安を比べ、②のほうが安ければ「見落とし」とする。
③安い順の上のほうで、同じ品の見分けで外した品（キャラの言葉はある）も3品まで出す（オーナーが目で確かめる用）。
結果は data/判定/最安値の点検.json。eBay の画面は開かない。値段は変えない。"""
import os, re, sys, json, urllib.parse
os.environ.setdefault("KIND", "figure")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, read_ledger, settings, ship_charge, num
import figure_judge as f
import fig_reprice as fr

eb = Ebay(); cfg = settings()
me = (cfg.get("店") or {}).get("セラー名", "ihdj_81").lower()
rows = read_ledger()
my_ids = {str(r.get("eBayの出品ID")) for r in rows if r.get("eBayの出品ID")}
mp = load_json(os.path.join(ROOT, "data", "フィギュア", "出品の英語.json"), {}) or {}
live = [r for r in rows if r.get("状態") == "出品中" and r["SKU"].startswith("GFG-")]
out = []


def sorted_search(q, used):
    filt = "buyingOptions:{FIXED_PRICE},conditionIds:{%s}" % ("3000|4000|5000|6000" if used else "1000|1500")
    if (f.timetable("フィギュアの判定") or {}).get("日本のセラーだけと比べる", True):
        filt += ",itemLocationCountry:JP"
    prm = {"q": q, "filter": filt, "limit": 200, "sort": "price"}
    _, j = eb.call("GET", "/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode(prm), kind="app",
                   headers={"X-EBAY-C-MARKETPLACE-ID": "EBAY_US", "X-EBAY-C-ENDUSERCTX": "contextualLocation=country=US,zip=10001"})
    return j.get("itemSummaries", []), j.get("total")


for r in live:
    m = mp.get(r["SKU"]) or {}
    g = m.get("英語") or {}
    if not g:
        out.append({"SKU": r["SKU"], "結果": "英語の見分けが無い（点検できない）"}); continue
    used = "新品" not in (m.get("状態") or "") and not re.search(r"\bNew\b", r.get("タイトル") or "")
    mine = round((num(r.get("売値(ドル)")) or 0) + ship_charge(r), 2)
    try:
        a = fr.comps_now(eb, g, used, me, my_ids)
        items, total = sorted_search(f.loose_q(g), used)
    except EbayError as e:
        out.append({"SKU": r["SKU"], "結果": "読めない " + err_text(e)[:150]}); continue
    b, ex = [], []
    chw = [w for w in re.findall(r"[a-z]{3,}", str(g.get("character") or "").lower())][:2]
    for it in items:
        t = it.get("title", "")
        if (it.get("seller") or {}).get("username", "").lower() == me or str(it.get("legacyItemId", "")) in my_ids:
            continue
        p = float((it.get("price") or {}).get("value") or 0)
        so = it.get("shippingOptions") or []
        sh = float(so[0]["shippingCost"].get("value") or 0) if so and so[0].get("shippingCost") else 0.0
        tot = round(p + sh, 2)
        ok = not (f.BAD_EN.search(t) or f.JUNK.search(t)) and f.must_ok(t, g)
        if ok:
            b.append((tot, t[:80], it.get("itemWebUrl", "")))
        elif chw and all(w in t.lower() for w in chw) and len(ex) < 3 and tot < mine:
            ex.append((tot, t[:80], it.get("itemWebUrl", "")))
    b.sort()
    minA = a[0][0] if a else None
    minB = b[0][0] if b else None
    allc = sorted(set([x[:2] for x in a] + [x[:2] for x in b]))
    rank = 1 + sum(1 for c in allc if c[0] < mine)
    res = {"SKU": r["SKU"], "タイトル": r.get("タイトル"), "うちの合計": mine, "URL": "https://www.ebay.com/itm/%s" % r.get("eBayの出品ID"),
           "ふだんの最安": minA, "安い順の最安": minB, "順位": rank, "競合の数": len(allc), "検索の件数": total,
           "安い順の上位": [list(x) for x in b[:3]], "外したが安い品": [list(x) for x in ex]}
    if minB is not None and (minA is None or minB < minA - 0.005):
        res["見落とし"] = True
    out.append(res)

save_json(os.path.join(ROOT, "data", "判定", "最安値の点検.json"), {"時刻": jst(), "品": out})
ok = [x for x in out if "順位" in x]
print("点検", len(out), "読めた", len(ok), "最安", sum(1 for x in ok if x["順位"] == 1), "2番目", sum(1 for x in ok if x["順位"] == 2),
      "3番目以下", sum(1 for x in ok if x["順位"] >= 3), "見落とし", sum(1 for x in ok if x.get("見落とし")), "外したが安い品あり", sum(1 for x in ok if x["外したが安い品"]))
