"""アニメ・フィギュアの新しい仕入れ先が GitHub から読めるかを試す（読むだけ・12/19 17:15 オーナー「オフモール・トレファク・まんだらけ」）。
結果は data/店の下調べ/アニメの仕入れ先の試し.json"""
import os, re, sys, time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, jst, save_json
from stock_watch import fetch

out = {"時刻": jst()}
W = "ねんどろいど"
# トレファク：キーワードで探す形を試す
tf = {}
for k in ("q", "keyword", "word", "kw"):
    u = "https://ec.treasure-f.com/search?%s=%s&order=newarrival&number=90&step=1" % (k, urllib.parse.quote(W))
    c, h = fetch(u); time.sleep(4)
    tf[k] = {"HTTP": c, "品": len((h or "").split('<li class="pj-search_item">')) - 1, "語の数": (h or "").count(W), "url": u}
out["トレファクの検索"] = tf
best = max(tf.values(), key=lambda v: (v["語の数"], v["品"]))
c, h = fetch(best["url"]); time.sleep(4)
ids = re.findall(r'href="/item/(\d+)"', h or "")
out["トレファクの品の名前"] = [re.sub(r"<[^>]+>|\s+", " ", t).strip()[:80] for t in re.findall(r'<p class="cm-typo_body_a cm-itemlist_text">([\s\S]*?)</p>', h or "")][:8]
if ids:
    c, h2 = fetch("https://ec.treasure-f.com/item/%s" % ids[0]); time.sleep(4)
    out["トレファクの商品"] = {"HTTP": c, "写真": list(dict.fromkeys(re.findall(r'(?:https://ec\.treasure-f\.com)?/images/[^"\']+\.(?:jpg|jpeg|png|webp)', h2 or "")))[:12],
                          "カートの印": bool(re.search(r"カートに入れる|カートへ", h2 or "")), "SOLD": bool(re.search(r"SOLD|売り切れ", h2 or "")), "長さ": len(h2 or "")}
# オフモール：ホビー・フィギュアのカテゴリを探す
c, h = fetch("https://netmall.hardoff.co.jp/"); time.sleep(4)
cats = {}
for cid, nm in re.findall(r'href="(?:https://netmall\.hardoff\.co\.jp)?/cate/(\d+)/"[^>]*>([\s\S]{0,60}?)</a>', h or ""):
    nm = re.sub(r"<[^>]+>|\s+", " ", nm).strip()
    if nm:
        cats[cid] = nm
out["オフモールのカテゴリ"] = {k: v for k, v in cats.items() if re.search(r"ホビー|フィギュア|おもちゃ|トイ|ゲーム|グッズ|プラモ|アニメ", v)} or dict(list(cats.items())[:60])
for cid in list(out["オフモールのカテゴリ"])[:3]:
    c, h3 = fetch("https://netmall.hardoff.co.jp/cate/%s/" % cid); time.sleep(4)
    names = []
    for part in (h3 or "").split('<div class="itemcolmn_item')[1:9]:
        g = lambda cls: re.sub(r"<[^>]+>|\s+", " ", (re.search(r'class="' + cls + r'"[^>]*>([\s\S]*?)</div>', part) or [None, ""])[1]).strip()
        names.append(" ".join(x for x in (g("item-brand-name"), g("item-name")) if x)[:70])
    out.setdefault("オフモールの品", {})[cid] = {"HTTP": c, "品": names}
# まんだらけ：GitHub の中のブラウザで
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(locale="ja-JP", user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
        md = {}
        pg.goto("https://order.mandarake.co.jp/order/listPage/list?keyword=" + urllib.parse.quote(W + " 507"), wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(7000)
        txt = pg.inner_text("body"); html = pg.content()
        links = list(dict.fromkeys(re.findall(r"/order/detailPage/item\?itemCode=\d+", html)))
        md["検索"] = {"品": len(links), "はじめ": txt[:300].replace("\n", " "), "ロボット": bool(re.search(r"captcha|ロボット|Access Denied|Just a moment", txt + html[:3000], re.I)),
                    "円": len(re.findall(r"[\d,]+\s*円", txt)), "在庫の言葉": re.findall(r"在庫[^\n]{0,15}|売り切れ|品切れ", txt)[:8]}
        if links:
            time.sleep(15)
            pg.goto("https://order.mandarake.co.jp" + links[0], wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(6000)
            t2 = pg.inner_text("body"); h2 = pg.content()
            md["商品"] = {"url": links[0], "名前": (re.search(r"<title>([\s\S]*?)</title>", h2) or [None, ""])[1][:100],
                        "写真": list(dict.fromkeys(re.findall(r'https://img\.mandarake\.co\.jp/[^"\']+\.(?:jpg|jpeg|png)', h2)))[:12],
                        "カートの印": bool(re.search(r"カートに入れる|カートへ", t2)), "在庫の言葉": re.findall(r"在庫[^\n]{0,20}|売り切れ|品切れ|店頭", t2)[:10], "値段": re.findall(r"[\d,]+\s*円", t2)[:5]}
        out["まんだらけ"] = md
        b.close()
except Exception as e:
    out["まんだらけ"] = {"エラー": str(e)[:300]}
save_json(os.path.join(ROOT, "data", "店の下調べ", "アニメの仕入れ先の試し.json"), out)
print(jst(), "トレファク", {k: (v["HTTP"], v["品"], v["語の数"]) for k, v in tf.items()}, "オフモールのカテゴリ", len(out["オフモールのカテゴリ"]), "まんだらけ", {k: (v if not isinstance(v, dict) else {kk: vv for kk, vv in v.items() if kk in ("品", "ロボット", "円")}) for k, v in out["まんだらけ"].items()})
