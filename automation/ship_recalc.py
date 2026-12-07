"""出品中の品の送料を、付属品（元箱・バッグ/ケース・充電器など）の分を入れて計算し直す。
11/30 07:19 オーナー「なぜ付属品が付いている場合、付属品を送料込みで計算して！」
- 付属品の見分け：出品の状態の説明の「Included: …」と、タイトルの「w/ …」（どちらも出品したときに仕入れ先の言葉から作ったもの）。
- 箱と重さ：出品の種類（オファーのカテゴリ → data/判定/種類.json）の箱と重さに、judge.acc_pack で付属品の分を足す。
- data/判定/付属品の送料_直し.json：{"本番": false} はドライラン（一覧だけ）。本番は台帳の「出品時の海外送料(円)」を上げる（下げない）。
  上げた品で最低利益の値段を割る品は、次の値段の調整が最低利益の値段まで上げる（14章）。
- 結果：data/判定/付属品の送料_直し_結果.json と Discord。"""
import os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, read_ledger, save_ledger, notify, settings, floor_price
import judge

EN = {
    "元箱": {"言葉": r"\b(original |orig\.? )?box(ed)?\b", "足すcm": 5, "足すg": 300},
    "バッグ・ケース": {"言葉": r"\b(camera bag|bag|carrying case|soft case|hard case|case|pouch)\b", "足すcm": 8, "足すg": 400},
    "付属品": {"言葉": r"\b(charger|battery|batteries|cable|cord|adapter|strap|remote|tripod|hood|filter|memory card|ear ?pieces?)\b",
             "1つごとg": 100, "2つ以上で足すcm": 3},
}
# 11/30 07:43 オーナー「全てやって！」：仕入れ先の説明文（日本語）も読む。日本語と英語の言葉を合わせた決まりで数える
JP = judge.ACC_PACK_DEFAULT
BOTH = {k: dict(EN[k], 言葉="(?:%s)|(?:%s)" % (JP[k]["言葉"], EN[k]["言葉"])) for k in EN}
BOTH["まとめて"] = JP["まとめて"]
import glob, cond_note
DESC = {}
for f in glob.glob(os.path.join(ROOT, "data", "判定", "仕入れ先の説明_*.json")):
    DESC.update(load_json(f, {}))
P = os.path.join(ROOT, "data", "判定", "付属品の送料_直し.json")
cfg = load_json(P, {"本番": False})
live = bool(cfg.get("本番"))
kinds = load_json(os.path.join(ROOT, "data", "判定", "種類.json"), {})
st = load_json(os.path.join(ROOT, "data", "判定", "送料表.json"), {})["FedEx"]
scfg = settings()
eb = Ebay()
rows = [r for r in read_ledger() if r.get("状態") == "出品中" and r.get("offerId") and not r["SKU"].startswith("STK-")]
if cfg.get("SKU"):   # 決まった品だけ（確かめるとき）
    rows = [r for r in rows if r["SKU"] in set(cfg["SKU"])]
out = {"時刻": jst(), "本番": live, "見た": 0, "付属品あり": 0, "送料が上がる": [], "読めない": 0, "種類が分からない": 0}
changed = []
for r in rows:
    sku = r["SKU"]
    try:
        it = eb.inventory_item(sku)
        o = [x for x in eb.offers_of(sku) if x.get("offerId") == r["offerId"]]
    except EbayError:
        out["読めない"] += 1
        continue
    out["見た"] += 1
    cat = str((o[0] if o else {}).get("categoryId") or "")
    k = kinds.get(cat)
    if not isinstance(k, dict) or not k.get("箱"):
        out["種類が分からない"] += 1
        continue
    title = (it.get("product") or {}).get("title") or ""
    cd = it.get("conditionDescription") or ""
    inc = " ".join(re.findall(r"Included:\s*([^.]*)\.", cd)) + " " + " ".join(re.findall(r"\bw/ ([A-Za-z ,&]+?)(?= From| Used| New| Near| Excellent| Good| Fair| Tested|$)", title))
    inc = re.sub(r"\b(no|without|not included)\b[^,;]*", "", inc, flags=re.I)
    inc += " " + str((cfg.get("手で足す") or {}).get(sku, ""))   # 写真でしか分からない付属品（オーナーが見て決めた品）
    src = (DESC.get(sku) or {}).get("説明") or ""
    if not src and cfg.get("説明も読む", True) and not re.search(r"mercari|fril\.jp|amazon\.", r.get("仕入元URL") or ""):
        src = cond_note.source_text({"url": r.get("仕入元URL") or ""})
    if cfg.get("写真も見る"):   # 写真にだけ写っているバッグ・ケース・箱（CLIP・photo_acc）
        try:
            import photo_acc
            inc += " " + photo_acc.detect((it.get("product") or {}).get("imageUrls") or [], only=photo_acc.BIG_ONLY)["言葉"]
        except Exception as e:
            out.setdefault("写真のエラー", str(e)[:200])
    if cfg.get("SKU"):
        out.setdefault("読んだ文", {})[sku] = {"出品の英語": inc, "仕入れ先の説明": src[:4000]}
    _hv = judge.heavy_base(k["重さ_g"], k["箱"], title + " " + src)[2]   # 12/07 22:56：重い・大きい型番
    if not (inc.strip() or src.strip() or _hv):
        continue
    w, bx, got = judge.acc_pack(k["重さ_g"], k["箱"], src, en_text=inc, model_text=title)
    if _hv:
        got = list(got) + [_hv]
    inc = inc + " | " + src
    if not got:
        continue
    out["付属品あり"] += 1
    old = int(float(r.get("出品時の海外送料(円)") or 0))
    new = judge.ship_fedex(w, bx, st)
    lower_ok = sku in set(cfg.get("下げてもよい") or [])   # 数えすぎた品を直すとき（オーナーの指示の範囲で）
    if not new or new == old or (new < old and not lower_ok):
        continue
    r2 = dict(r, **{"出品時の海外送料(円)": str(new)})
    fp_old, fp_new = floor_price(r, scfg), floor_price(r2, scfg)
    plan = {"SKU": sku, "タイトル": title[:70], "付属品": got, "根拠": inc[:300].replace("\n", " "), "送料_前": old, "送料_後": new, "売値": r.get("売値(ドル)"),
            "最低利益の値段_前": fp_old, "最低利益の値段_後": fp_new, "値上げが要る": bool(fp_new and float(r.get("売値(ドル)") or 0) < fp_new)}
    out["送料が上がる"].append(plan)
    if live:
        r["出品時の海外送料(円)"] = str(new)
        changed.append(r)
    time.sleep(0.2)
if live and changed:
    save_ledger(changed, ["出品時の海外送料(円)"], "付属品の送料_直し")
    cfg["本番"] = False
    save_json(P, cfg)
save_json(os.path.join(ROOT, "data", "判定", "付属品の送料_直し_結果.json"), out)
up = out["送料が上がる"]
msg = "【付属品の送料の直し】%s %s：出品中 %d品を見た・付属品あり %d品・送料が上がる %d品（うち値上げが要る %d品）%s" % (
    jst(), "本番" if live else "ドライラン", out["見た"], out["付属品あり"], len(up), sum(1 for x in up if x["値上げが要る"]),
    "・台帳の送料を直した" if live else "")
print(msg)
notify(msg)
