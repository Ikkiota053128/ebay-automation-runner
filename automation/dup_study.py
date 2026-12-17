"""ほかのセラーの重複出品を探す（読むだけ・手で動かす）。
12/17 09:53 オーナー「このセラーの重複しゅっぴん探して」（eBay の品 287788512763）。
- Browse の getItem で品からセラーを読み、そのセラーの出品中の品（セラーで絞る・カテゴリごと）を読む。eBay の画面は開かない。
- 同じ品番（epid）か、同じタイトル（数字と言葉）の品を「重複」としてまとめる。結果は data/判定/重複の研究.json。
"""
import json, os, re, sys, urllib.parse, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, save_json, browse_stopped

ITEM = os.environ.get("DUP_ITEM", "287788512763")
H = {"X-EBAY-C-MARKETPLACE-ID": "EBAY_US", "X-EBAY-C-ENDUSERCTX": "contextualLocation=country=US,zip=10001"}
CATS = ["20081", "550", "2984", "267", "12576", "625", "15032", "11450", "11116", "1", "58058", "293", "14339", "237", "11232", "45100", "99", "172008", "26395", "11700", "281", "11233", "619", "1281", "870", "316", "888", "64482", "260", "1305", "220", "3252", "1249", "6000", "183454", "2536", "261328"]   # 12/17 09:55「全ての出品確認して！」：eBay の大きいカテゴリを全部


def get(eb, path):
    _, j = eb.call("GET", path, kind="app", headers=H)
    return j


def norm(t):
    t = re.sub(r"(?i)\b(japanese|japan|jp|pokemon|card|cards|tcg|nm|mint|lp|mp|hp|holo|rare)\b", " ", t or "")
    return re.sub(r"\s+", " ", re.sub(r"[^\w/]+", " ", t.lower())).strip()


def main():
    eb = Ebay()
    if not eb.ready() or browse_stopped():
        print("鍵が無い・Browse が止まっている"); return 0
    cands = [x for x in os.environ.get("DUP_SELLER", "").split(",") if x.strip()]
    it, seller = {}, None
    if cands:   # 12/17 09:54：店の名前から探す（セラー名の候補を順に試す）
        for c in cands:
            for cat in ("1", "220", "183454", "11116"):
                try:
                    j = get(eb, "/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode({"category_ids": cat, "filter": "sellers:{%s}" % c.strip(), "limit": 50}))
                except EbayError:
                    continue
                if any(((x.get("seller") or {}).get("username") or "").lower() == c.strip().lower() for x in j.get("itemSummaries", []) or []):
                    seller = c.strip(); break
            if seller:
                break
        if not seller:
            print("セラーが見つからない", cands); return 0
    else:
        it = get(eb, "/buy/browse/v1/item/get_item_by_legacy_id?legacy_item_id=" + ITEM)
        seller = (it.get("seller") or {}).get("username")
    print("セラー", seller, "fb", (it.get("seller") or {}).get("feedbackScore"))
    seen, items = set(), []
    for c in CATS:
        for off in range(0, 9800, 200):
            prm = {"category_ids": c, "filter": "sellers:{%s}" % seller, "limit": 200, "offset": off}
            try:
                j = get(eb, "/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode(prm))
            except EbayError as e:
                print(c, off, err_text(e)[:150]); break
            got = j.get("itemSummaries", []) or []
            for x in got:
                if ((x.get("seller") or {}).get("username") or "").lower() != (seller or "").lower() or x.get("itemId") in seen:
                    continue
                seen.add(x.get("itemId"))
                items.append({"id": (x.get("legacyItemId") or x.get("itemId")), "title": x.get("title", ""), "epid": x.get("epid"),
                              "price": float((x.get("price") or {}).get("value") or 0), "cond": x.get("condition", ""),
                              "cat": ((x.get("categories") or [{}])[0]).get("categoryName", ""), "url": x.get("itemWebUrl", "").split("?")[0]})
            if len(got) < 200 or off + 200 >= int(j.get("total") or 0):
                break
        print("カテゴリ", c, "累計", len(items))
    by_t, by_e = collections.defaultdict(list), collections.defaultdict(list)
    for x in items:
        by_t[norm(x["title"])].append(x)
        if x["epid"]:
            by_e[x["epid"]].append(x)
    dup_t = {k: v for k, v in by_t.items() if len(v) > 1}
    dup_e = {k: v for k, v in by_e.items() if len(v) > 1}
    same = [x for x in items if x["epid"] and x["epid"] == it.get("epid")] or by_t.get(norm(it.get("title", "")), [])
    out = {"時刻": jst(), "元の品": {"id": ITEM, "title": it.get("title"), "epid": it.get("epid"), "price": (it.get("price") or {}).get("value")},
           "セラー": seller, "出品中": len(items), "元の品と同じ": same,
           "同じタイトル": sorted(dup_t.values(), key=len, reverse=True), "同じ品番": sorted(dup_e.values(), key=len, reverse=True)}
    save_json(os.path.join(ROOT, "data", "判定", "重複の研究_%s.json" % seller), out)
    print("出品中", len(items), "同じタイトルの組", len(dup_t), "同じ品番の組", len(dup_e), "元の品と同じ", len(same))
    return 0


if __name__ == "__main__":
    sys.exit(main())
