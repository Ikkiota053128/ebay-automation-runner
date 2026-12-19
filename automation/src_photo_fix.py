"""出品中の品の写真を、仕入れ先の写真ぜんぶ（この品の写真だけ）にそろえる（12/19 17:19 オーナー「仕入先の写真全てつかって！」）。
対象：仕入元が Yahoo!フリマ・ヤフオクの出品中の品（SKUS で絞れる）。仕入れ先の写真＝判定と出品と同じ読み方（ほかの品のリンクより前）＋1枚目と同じ出品者の写真だけ。
eBay の写真の枚数が仕入れ先とちがう品（ほかの品の写真が混ざった・足りない）を、補正してから上げ直し、読み直して確かめる。
DRY=1 のときは枚数を比べるだけ。結果は data/判定/仕入れ先の写真の直し.json"""
import os, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, save_json, read_ledger, timetable
from judge_list import more_photos
from manual_intake import same_seller
import photo_bright

DRY = os.environ.get("DRY", "1") == "1"
SKUS = [s for s in os.environ.get("SKUS", "").replace(",", " ").split() if s]
CL = {"Content-Language": "en-US"}
eb = Ebay()
rows = [r for r in read_ledger() if r.get("状態") == "出品中" and r.get("offerId")
        and ("paypayfleamarket" in (r.get("仕入元URL") or "") or "auctions.yahoo" in (r.get("仕入元URL") or ""))]
if SKUS:
    rows = [r for r in rows if r["SKU"] in SKUS]
out = {"時刻": jst(), "本番": not DRY, "品": []}
for r in rows:
    x = {"SKU": r["SKU"], "仕入元": r["仕入元URL"]}
    try:
        src = same_seller(more_photos({"url": r["仕入元URL"], "title": r.get("タイトル") or "", "photos": []}) or [])
        it = eb.inventory_item(r["SKU"])
        cur = (it.get("product") or {}).get("imageUrls") or []
        x.update({"仕入れ先の写真": len(src), "eBayの写真": len(cur)})
        if len(src) < 1:
            x["結果"] = "仕入れ先の写真が読めない（売り切れかも）"; out["品"].append(x); continue
        if len(src) == len(cur):
            x["結果"] = "同じ枚数"; out["品"].append(x); continue
        if DRY:
            x["結果"] = "直す（ドライラン）"; out["品"].append(x); continue
        new = photo_bright.brighten_all(src[:24], eb, r["SKU"], (timetable("判定と出品") or {}).get("写真の補正") or {}) or src[:24]
        it["product"]["imageUrls"] = new
        body = {k: v for k, v in it.items() if k in ("product", "condition", "conditionDescription", "conditionDescriptors", "availability", "packageWeightAndSize", "locale")}
        eb.call("PUT", "/sell/inventory/v1/inventory_item/" + urllib.parse.quote(r["SKU"], safe=""), body, headers=CL)
        chk = (eb.inventory_item(r["SKU"]).get("product") or {}).get("imageUrls") or []
        x.update({"直したあと": len(chk), "結果": "直した" if len(chk) == len(new) else "読み直しで枚数が合わない"})
    except EbayError as e:
        x["結果"] = "エラー " + err_text(e)[:200]
    except Exception as e:
        x["結果"] = "エラー " + str(e)[:200]
    out["品"].append(x)
save_json(os.path.join(ROOT, "data", "判定", "仕入れ先の写真の直し.json"), out)
import collections
print(jst(), "本番" if not DRY else "ドライラン", len(out["品"]), dict(collections.Counter(x["結果"][:12] for x in out["品"])))
