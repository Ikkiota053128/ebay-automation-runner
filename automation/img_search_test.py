"""eBay の「画像で探す」（Browse API search_by_image）の試し（読むだけ・12/19 18:35 オーナー「案１やって」）。
出品中のフィギュア20品（GFG-014555 を入れる）について、仕入れ先の写真（eBay に上げたうちの1枚目）で探し、
①名前で同じ品とした競合（fig_reprice.comps_now）②画像の検索に出た品 ③両方に入る品 の最安と顔ぶれを比べる。
値段は変えない。eBay の画面は開かない。結果は data/判定/画像で探すの試し.json"""
import os, re, sys, base64, urllib.parse, urllib.request
os.environ.setdefault("KIND", "figure")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, read_ledger, settings, num
import figure_judge as f
import fig_reprice as fr
import photo_bright as pb

eb = Ebay(); cfg = settings()
me = (cfg.get("店") or {}).get("セラー名", "ihdj_81").lower()
rows = read_ledger()
my_ids = {str(r.get("eBayの出品ID")) for r in rows if r.get("eBayの出品ID")}
mp = load_json(os.path.join(ROOT, "data", "フィギュア", "出品の英語.json"), {}) or {}
live = [r for r in rows if r.get("状態") == "出品中" and r["SKU"].startswith("GFG-") and r["SKU"] in mp]
want = [s for s in os.environ.get("SKUS", "GFG-014555").replace(",", " ").split() if s]
pick = [r for r in live if r["SKU"] in want] + [r for r in live if r["SKU"] not in want]
pick = pick[: int(os.environ.get("N", "20"))]
H = {"X-EBAY-C-MARKETPLACE-ID": "EBAY_US", "X-EBAY-C-ENDUSERCTX": "contextualLocation=country=US,zip=10001"}


def tot(it):
    p = float((it.get("price") or {}).get("value") or 0)
    so = it.get("shippingOptions") or []
    sh = float(so[0]["shippingCost"].get("value") or 0) if so and so[0].get("shippingCost") else 0.0
    return round(p + sh, 2)


def img_search(img_bytes, used):
    from PIL import Image
    import io
    im = Image.open(io.BytesIO(img_bytes)).convert("RGB"); im.thumbnail((800, 800))
    b = io.BytesIO(); im.save(b, "JPEG", quality=85)
    filt = "buyingOptions:{FIXED_PRICE},conditionIds:{%s},itemLocationCountry:JP" % ("3000|4000|5000|6000" if used else "1000|1500")
    out = []
    for sort in (None, "price"):
        prm = {"filter": filt, "limit": 100}
        if sort:
            prm["sort"] = sort
        try:
            _, j = eb.call("POST", "/buy/browse/v1/item_summary/search_by_image?" + urllib.parse.urlencode(prm),
                           {"image": base64.b64encode(b.getvalue()).decode()}, kind="app", headers=H)
        except EbayError as e:
            return None, err_text(e)[:300]
        for it in j.get("itemSummaries", []):
            if (it.get("seller") or {}).get("username", "").lower() == me or str(it.get("legacyItemId", "")) in my_ids:
                continue
            if all(it.get("itemId") != x.get("itemId") for x in out):
                out.append(it)
    return out, None


res = []
for r in pick:
    m = mp.get(r["SKU"]) or {}
    g = m.get("英語") or {}
    used = "新品" not in (m.get("状態") or "") and not re.search(r"\bNew\b", r.get("タイトル") or "")
    x = {"SKU": r["SKU"], "タイトル": r.get("タイトル"), "うちの値段": num(r.get("売値(ドル)"))}
    try:
        inv = eb.inventory_item(r["SKU"])
        ph = ((inv.get("product") or {}).get("imageUrls") or [None])[0]
        names = fr.comps_now(eb, g, used, me, my_ids)   # [(合計, タイトル, URL)]
        hits, err = img_search(pb.get_bytes(ph), used)
    except Exception as e:
        x["結果"] = "読めない " + str(e)[:200]; res.append(x)
        if "2001" in str(e):
            break
        continue
    if hits is None:
        x["結果"] = "画像の検索がエラー " + (err or ""); res.append(x); continue
    hit_urls = {it.get("itemWebUrl", "").split("?")[0] for it in hits}
    hit_ids = {re.sub(r"\D", "", it.get("legacyItemId", "") or "") for it in hits}
    def in_hits(u):
        i = (re.search(r"/itm/(\d+)", u or "") or [None, ""])[1]
        return (u or "").split("?")[0] in hit_urls or (i and i in hit_ids)
    both = [c for c in names if in_hits(c[2])]
    img_named = [it for it in hits if f.must_ok(it.get("title", ""), g)]
    x.update({
        "名前だけ": {"数": len(names), "最安": names[0][0] if names else None, "上位": [[c[0], c[1][:70]] for c in names[:5]]},
        "画像だけ": {"数": len(hits), "最安": min((tot(it) for it in hits), default=None),
                  "上位": [[tot(it), it.get("title", "")[:70]] for it in sorted(hits, key=tot)[:8]]},
        "両方": {"数": len(both), "最安": both[0][0] if both else None, "上位": [[c[0], c[1][:70]] for c in both[:5]]},
        "画像で名前も合う": {"数": len(img_named), "最安": min((tot(it) for it in img_named), default=None),
                       "上位": [[tot(it), it.get("title", "")[:70]] for it in sorted(img_named, key=tot)[:5]]},
        "結果": "ok"})
    res.append(x)
save_json(os.path.join(ROOT, "data", "判定", "画像で探すの試し.json"), {"時刻": jst(), "品": res})
print(jst(), "品", len(res), sum(1 for x in res if x.get("結果") == "ok"))
