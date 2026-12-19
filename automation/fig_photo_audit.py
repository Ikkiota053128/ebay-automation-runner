"""写真の見比べの点検（読むだけ・12/19 16:44 オーナー「名前も確認しつつ、写真と見比べることもできる?」→「はい」）。
出品中のフィギュアごとに、名前で同じ品とした競合（fig_reprice.comps_now と同じ見方）の1枚目の写真と、
うちの1枚目の写真を無料の画像AI（CLIP・GitHub の中で動く）で比べ、似ている度合い（0〜1）を出す。
値段は変えない。eBay の画面は開かない。結果は data/判定/写真の見比べ.json。"""
import os, re, sys, urllib.parse
os.environ.setdefault("KIND", "figure")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, read_ledger, settings, ship_charge, num
import figure_judge as f
import photo_acc as pa

LOW = float(os.environ.get("PHOTO_LOW", "0.75"))   # 仮の線。結果を見て決める
eb = Ebay(); cfg = settings()
me = (cfg.get("店") or {}).get("セラー名", "ihdj_81").lower()
rows = read_ledger()
my_ids = {str(r.get("eBayの出品ID")) for r in rows if r.get("eBayの出品ID")}
mp = load_json(os.path.join(ROOT, "data", "フィギュア", "出品の英語.json"), {}) or {}
live = [r for r in rows if r.get("状態") == "出品中" and r["SKU"].startswith("GFG-")]

import torch
model, proc = pa._load()
_cache = {}


def vec(url):
    if url in _cache:
        return _cache[url]
    im = pa._img(url)
    with torch.no_grad():
        v = model.get_image_features(**proc(images=im, return_tensors="pt"))
        if not torch.is_tensor(v):   # 新しい transformers は出力の箱を返す
            v = v.pooler_output if getattr(v, "pooler_output", None) is not None else v.image_embeds
            if v.shape[-1] != model.config.projection_dim:
                v = model.visual_projection(v)
    v = v / v.norm(dim=-1, keepdim=True)
    _cache[url] = v
    return v


def comps(g, used):
    filt = "buyingOptions:{FIXED_PRICE},conditionIds:{%s}" % ("3000|4000|5000|6000" if used else "1000|1500")
    out = []
    for it in f.browse_both(eb, f.loose_q(g), filt):
        t = it.get("title", "")
        if (it.get("seller") or {}).get("username", "").lower() == me or str(it.get("legacyItemId", "")) in my_ids:
            continue
        if f.BAD_EN.search(t) or f.JUNK.search(t) or not f.must_ok(t, g):
            continue
        p = float((it.get("price") or {}).get("value") or 0)
        so = it.get("shippingOptions") or []
        sh = float(so[0]["shippingCost"].get("value") or 0) if so and so[0].get("shippingCost") else 0.0
        img = (it.get("image") or {}).get("imageUrl")
        if p and img:
            out.append((round(p + sh, 2), t[:80], it.get("itemWebUrl", ""), img))
    out.sort()
    return out[:5]


res = []
for r in live:
    m = mp.get(r["SKU"]) or {}
    g = m.get("英語") or {}
    x = {"SKU": r["SKU"], "タイトル": r.get("タイトル"), "うちの合計": round((num(r.get("売値(ドル)")) or 0) + ship_charge(r), 2)}
    if not g:
        x["結果"] = "英語の見分けが無い"; res.append(x); continue
    try:
        _, inv = eb.call("GET", "/sell/inventory/v1/inventory_item/" + urllib.parse.quote(r["SKU"]))
        mine = ((inv.get("product") or {}).get("imageUrls") or [None])[0]
        x["うちの写真"] = mine
        used = "新品" not in (m.get("状態") or "") and not re.search(r"\bNew\b", r.get("タイトル") or "")
        cs = comps(g, used)
    except EbayError as e:
        x["結果"] = "読めない " + err_text(e)[:80]; res.append(x)
        if "2001" in err_text(e):
            break
        continue
    if not mine or not cs:
        x["結果"] = "写真か競合が無い"; res.append(x); continue
    mv = vec(mine)
    L = []
    for tot, t, u, img in cs:
        try:
            s = round(float((mv @ vec(img).T).item()), 3)
        except Exception as e:
            s = None
        L.append({"合計": tot, "タイトル": t, "URL": u, "写真": img, "似ている": s, "見立て": (None if s is None else ("似ている" if s >= LOW else "似ていない"))})
    x["競合"] = L
    x["結果"] = "似ていない競合あり" if any(c["見立て"] == "似ていない" for c in L) else "全部似ている"
    res.append(x)

import collections
c = collections.Counter(x["結果"] for x in res)
sims = [cc["似ている"] for x in res for cc in x.get("競合", []) if cc["似ている"] is not None]
save_json(os.path.join(ROOT, "data", "判定", "写真の見比べ.json"), {"時刻": jst(), "線": LOW, "品": res})
print(jst(), "品", len(res), dict(c), "比べた写真", len(sims))
