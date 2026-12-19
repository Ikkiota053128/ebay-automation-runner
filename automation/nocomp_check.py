"""競合なし（コストプラス）で出したフィギュアの点検（読むだけ・手で動かす）。
12/19 12:06 オーナー「はい」：見分けを少しゆるめて eBay をもう一度調べ、最安より30%以上高い品の一覧を出す。
同じ品の2品目かもしれない品（同じキャラクター・同じ賞）も一覧にする。値段は変えない。eBay の画面は開かない。
結果は data/判定/競合なしの点検.json。"""
import collections, json, os, re, sys, statistics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, read_ledger

ME = "ihdj_81"
# 12/19 20:40（AIのまちがい・25章⑤）：言葉の頭に \b が無く「Kimono Figure」を「no figure」、「Pilot」を「lot」と読んで、安い同じ品を外していた
BAD = re.compile(r"\b(?:custom|bootleg|knock ?off|replica|repaint|fan ?made|unofficial|garage kit|resin|lot\b|lot of|set of|bundle|"
                 r"\bset\b|complete set|\bx ?\d+\b|junk|broken|parts only|for parts|box only|empty box|no figure|"
                 r"acrylic|keychain|key chain|card\b|badge|sticker|poster|towel|plush|rubber|mini figure)", re.I)
rec = load_json(os.path.join(ROOT, "data", "判定", "出品時の記録.json"), {}) or {}
eng = load_json(os.path.join(ROOT, "data", "フィギュア", "出品の英語.json"), {}) or {}
split = (load_json(os.path.join(ROOT, "data", "判定", "送料を分ける.json"), {}) or {}).get("品") or {}
live = {r["SKU"]: r for r in read_ledger() if r.get("状態") == "出品中" and r["SKU"].startswith("GFG")}
my_ids = {str(r.get("eBayの出品ID") or "") for r in read_ledger()}
skus = [k for k, v in rec.items() if k in live and str(v.get("位置", "")).startswith("競合なし")]
eb = Ebay()


def words(s):
    return [w for w in re.findall(r"[A-Za-z0-9]+", str(s or "")) if len(w) >= 3 and w.lower() not in
            {"the", "and", "figure", "prize", "ichiban", "kuji", "bandai", "spirits", "ver", "version"}]


def prize_ok(t, p):
    if not p:
        return True
    p = str(p).strip()
    if p.lower().startswith("last"):
        return bool(re.search(r"last ?one", t, re.I))
    return bool(re.search(r"\b%s ?prize\b|\bprize ?%s\b" % (re.escape(p), re.escape(p)), t, re.I))


out = []
for sku in skus:
    r = live[sku]
    g = (eng.get(sku) or {}).get("英語") or {}
    title = r.get("タイトル", "")
    char = g.get("key_character") or g.get("character") or ""
    cw = words(char)[:2] or words(title)[2:4]
    prize = g.get("prize") or ""
    m = re.search(r"\b([A-H]) Prize\b|\bPrize ([A-H])\b|(Last One)", title)
    if not prize and m:
        prize = m.group(1) or m.group(2) or m.group(3)
    qs = [" ".join(x for x in [g.get("line") or ("Ichiban Kuji" if "Ichiban" in title else ""), g.get("series"), char,
                                ("%s Prize" % prize) if prize else ""] if x)]
    qs.append(" ".join(x for x in [g.get("series"), char] if x) or " ".join(words(title)[:4]))
    seen, comps = set(), []
    for q in [q for q in qs if q and len(q) >= 6]:
        try:
            items = eb.browse(q, "buyingOptions:{FIXED_PRICE}")
        except EbayError as e:
            print("browse", sku, err_text(e)[:120]); continue
        for it in items:
            iid = it.get("itemId")
            t = it.get("title", "")
            if iid in seen or (it.get("seller") or {}).get("username", "").lower() == ME or str(it.get("legacyItemId", "")) in my_ids:
                continue
            seen.add(iid)
            tl = t.lower()
            if cw and not all(w.lower() in tl for w in cw):
                continue
            if not prize_ok(t, prize) or BAD.search(t):
                continue
            p = float((it.get("price") or {}).get("value") or 0)
            so = it.get("shippingOptions") or []
            sh = float(so[0]["shippingCost"].get("value") or 0) if so and so[0].get("shippingCost") else 0.0
            if p:
                comps.append({"合計": round(p + sh, 2), "タイトル": t[:90], "状態": it.get("condition", ""),
                              "国": (it.get("itemLocation") or {}).get("country", ""), "id": it.get("legacyItemId")})
    comps.sort(key=lambda c: c["合計"])
    mine = round(float(r.get("売値(ドル)") or 0) + (5.99 if sku in split else 0), 2)
    low = comps[0]["合計"] if comps else None
    out.append({"SKU": sku, "タイトル": title, "うちの合計": mine, "仕入値": r.get("仕入値(円)"), "見つけた数": len(comps),
                "最安": low, "真ん中": round(statistics.median([c["合計"] for c in comps]), 2) if comps else None,
                "最安より_%": round((mine / low - 1) * 100) if low else None, "安い順3品": comps[:3],
                "キャラ": char, "賞": prize, "検索": qs})
    print(sku, mine, len(comps), low)

# 同じ品の2品目かもしれない品（同じキャラクター・同じ賞・同じ作品）
grp = collections.defaultdict(list)
for sku, r in live.items():
    g = (eng.get(sku) or {}).get("英語") or {}
    k = (str(g.get("series", "")).lower(), str(g.get("key_character") or g.get("character") or "").lower(), str(g.get("prize", "")).lower())
    if k[1]:
        grp[k].append({"SKU": sku, "タイトル": r.get("タイトル", ""), "売値": r.get("売値(ドル)"), "商品名": (eng.get(sku) or {}).get("商品名", "")[:60],
                       "くじ": g.get("kuji_title", "")})
dups = [{"作品・キャラ・賞": list(k), "品": v} for k, v in grp.items() if len(v) > 1]
hi = [x for x in out if x["最安より_%"] is not None and x["最安より_%"] >= 30]
save_json(os.path.join(ROOT, "data", "判定", "競合なしの点検.json"),
          {"時刻": jst(), "_メモ": "読むだけ。値段は変えていない（12/19 12:06 オーナー「はい」）", "品": out,
           "30%以上高い": len(hi), "見つからない": sum(1 for x in out if not x["見つけた数"]), "同じ品かもしれない": dups})
print("点検", len(out), "30%以上高い", len(hi), "見つからない", sum(1 for x in out if not x["見つけた数"]), "同じ品かも", len(dups))
