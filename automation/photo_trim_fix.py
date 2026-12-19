"""出品中の品の写真を直す（12/19 17:40 オーナー「Yahoo!ショッピングの写真を、いちばん大きい 1000 にする」「余白の広い写真だけ、正方形にせず余白を少し切る　２つやって」）。
- 仕入元が Yahoo!ショッピングの品：仕入れ先の写真をいちばん大きい版（/i/z/・1000×1000）で読み直し、明るさの補正と余白の切り（photo_bright.fix_one）をして上げ直す。
- ほかの品：今の eBay の写真（いちばん大きい版）のうち、余白の広い写真だけ切る（明るさは補正済みなので二度かけない）。切る写真が無い品は変えない。
- N 品まで（10章：まず20品）。SKUS で絞れる。結果は data/判定/写真の余白の直し.json"""
import io, os, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, save_json, load_json, read_ledger, timetable
import photo_bright as pb
from judge_list import more_photos
from PIL import Image

N = int(os.environ.get("N", "20"))
SKUS = [s for s in os.environ.get("SKUS", "").replace(",", " ").split() if s]
CL = {"Content-Language": "en-US"}
cfg = (timetable("判定と出品") or {}).get("写真の補正") or {}
eb = Ebay()
P = os.path.join(ROOT, "data", "判定", "写真の余白の直し.json")
prev = load_json(P, {}) or {}
done = set(prev.get("済み") or [])
rows = [r for r in read_ledger() if r.get("状態") == "出品中" and r.get("offerId") and not r["SKU"].startswith("STK-")]
rows = [r for r in rows if r["SKU"] in SKUS] if SKUS else [r for r in rows if r["SKU"] not in done]
rows.sort(key=lambda r: 0 if "shopping.yahoo" in (r.get("仕入元URL") or "") else 1)
out = {"時刻": jst(), "品": [], "済み": sorted(done)}
n = 0
for r in rows:
    if n >= N:
        break
    sku = r["SKU"]; x = {"SKU": sku}
    try:
        it = eb.inventory_item(sku)
        cur = (it.get("product") or {}).get("imageUrls") or []
        if not cur:
            continue
        new, changed = [], 0
        if "shopping.yahoo" in (r.get("仕入元URL") or ""):
            src = more_photos({"url": r["仕入元URL"], "title": r.get("タイトル") or "", "photos": []}) or []
            src = [u for u in src if "item-shopping.c.yimg.jp/i/z/" in u]
            if len(src) >= len(cur):
                for i, u in enumerate(src[:24]):
                    data, _, _ = pb.fix_one(pb.get_bytes(u), dict(cfg, **{"余白を切る": True}), first=(i == 0))
                    p = os.path.join(pb.TMP, "%s_t%02d.jpg" % (sku, i)); os.makedirs(pb.TMP, exist_ok=True); open(p, "wb").write(data)
                    new.append(eb.upload_image(p))
                changed = len(new); x["やり方"] = "Yahoo!ショッピングの1000の写真（%d枚）" % len(new)
        if not new:
            for i, u in enumerate(cur):
                im = Image.open(io.BytesIO(pb.get_bytes(u))).convert("RGB")
                t = pb.trim(im, float(cfg.get("余白を切る線", 0.55)))
                if t.size != im.size:
                    b = io.BytesIO(); t.save(b, "JPEG", quality=92)
                    p = os.path.join(pb.TMP, "%s_c%02d.jpg" % (sku, i)); os.makedirs(pb.TMP, exist_ok=True); open(p, "wb").write(b.getvalue())
                    new.append(eb.upload_image(p)); changed += 1
                else:
                    new.append(u)
            x["やり方"] = "余白を切った写真 %d枚" % changed
        out["済み"].append(sku)
        if not changed:
            x["結果"] = "変えない（余白の広い写真なし）"; out["品"].append(x); continue
        it["product"]["imageUrls"] = new
        body = {k: v for k, v in it.items() if k in ("product", "condition", "conditionDescription", "conditionDescriptors", "availability", "packageWeightAndSize", "locale")}
        eb.call("PUT", "/sell/inventory/v1/inventory_item/" + urllib.parse.quote(sku, safe=""), body, headers=CL)
        chk = (eb.inventory_item(sku).get("product") or {}).get("imageUrls") or []
        x["結果"] = "直した" if len(chk) == len(new) else "読み直しで枚数が合わない"
        n += 1
    except EbayError as e:
        x["結果"] = "エラー " + err_text(e)[:200]
    except Exception as e:
        x["結果"] = "エラー " + str(e)[:200]
    out["品"].append(x)
out["済み"] = sorted(set(out["済み"]))
save_json(P, out)
import collections
print(jst(), "直した品", n, dict(collections.Counter(x.get("結果", "")[:10] for x in out["品"])))
