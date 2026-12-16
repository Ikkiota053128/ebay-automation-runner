"""出品中のフィギュア・グッズのタイトルに、仕入れ先に書いてある状態・メーカー・スケール・材質・大きさ・年を入れる案を作る（読むだけ）。
12/16 22:51 オーナー「すべていれて！今後の出品もこうのようにして！ルールぶっくにいれて」。
- 仕入れ先の商品名・説明：前に読んだ記録（候補・仕入れ先の説明）→ 無ければ商品ページを開いて読む（GitHub の中のブラウザ・品の間8〜12秒）。
- 案は data/判定/タイトルの仕様の案.json。eBay に入れるのは、出品の編集の「タイトルの直し」（Claude がオーナーの OK で列に入れる）。
"""
import glob, json, os, random, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, jst, load_json, save_json, read_ledger
import fig_spec, title_make

OUT = os.path.join(ROOT, "data", "判定", "タイトルの仕様の案.json")


def known_text():
    got = {}
    for f in glob.glob(os.path.join(ROOT, "data", "*", "候補.json")) + glob.glob(os.path.join(ROOT, "data", "手動", "型番なし", "候補.json")):
        for x in load_json(f, []) if isinstance(load_json(f, []), list) else []:
            if isinstance(x, dict) and x.get("url"):
                got[x["url"]] = (x.get("title", ""), x.get("説明", ""))
    for f in glob.glob(os.path.join(ROOT, "data", "判定", "仕入れ先の説明_*.json")):
        d = load_json(f, {})
        if isinstance(d, dict):
            for u, v in d.items():
                if isinstance(v, str) and u not in got:
                    got[u] = ("", v)
    return got


def main():
    rows = [r for r in read_ledger() if r.get("状態") == "出品中" and r["SKU"].startswith(("GFG-", "GMN-"))]
    got = known_text()
    need = [r for r in rows if not (got.get(r.get("仕入元URL") or "") or ("", ""))[0]]
    if need:
        from playwright.sync_api import sync_playwright
        import page_desc
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(locale="ja-JP", user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
            for r in need:
                u = r.get("仕入元URL") or ""
                if not u.startswith("http"):
                    continue
                try:
                    pg.goto(u, wait_until="domcontentloaded", timeout=45000)
                    pg.wait_for_timeout(4000)
                    body = pg.inner_text("body")[:20000]
                    html = pg.content()
                    t = (pg.title() or "").split("|")[0].split(" - ")[0].strip()
                    h1 = pg.locator("h1").first
                    if h1.count():
                        t = h1.inner_text(timeout=2000).strip() or t
                    got[u] = (t, page_desc.item_desc(pg, body, html) or body[:4000])
                    print("読めた", r["SKU"])
                except Exception as e:
                    print("読めない", r["SKU"], str(e)[:120])
                time.sleep(random.uniform(8, 12))
            b.close()
    out = {"時刻": jst(), "案": []}
    for r in rows:
        jt, d = got.get(r.get("仕入元URL") or "", ("", ""))
        sp = fig_spec.spec(jt, d)
        new, added = fig_spec.apply(r["タイトル"], sp)
        new = title_make.no_waste(new)
        out["案"].append({"SKU": r["SKU"], "今": r["タイトル"], "新": new, "足す": added, "読めた": bool(jt or d),
                         "仕様": {k: v for k, v in sp.items() if v}})
    save_json(OUT, out)
    ch = [x for x in out["案"] if x["新"] != x["今"]]
    print("出品中", len(rows), "変わる", len(ch), "読めない", sum(not x["読めた"] for x in out["案"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
