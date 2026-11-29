"""写真に写っている付属品を、無料の画像AI（CLIP・openai/clip-vit-base-patch32）で見つける。
11/30 07:43 オーナー「全てやって！」（付属品が写真にしか写っていない品も、送料に入れる）。お金はかからない（GitHub の中で動かす）。
- 写真1枚ずつ、「何が写っているか」の言葉の中でいちばん近いものを選ぶ。付属品の言葉が決まった確からしさ以上なら、その付属品があるとする。
- 返事は judge.acc_pack に渡せる日本語の言葉（例「カメラバッグ 充電器 ケーブル 元箱」）。
- 使い方：found = detect(写真のURLの一覧) → {"付属品": [...], "言葉": "…", "写真ごと": [...]}
- 単独で動かすと（python photo_acc.py）、出品中の品のドライラン（読むだけ）：data/判定/写真の付属品.json。"""
import io, os, re, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 写っている物の言葉（英語で聞く）と、付属品のときの日本語（acc_pack の言葉）
LABELS = [
    ("a camera bag", "カメラバッグ"), ("a soft carrying case or pouch", "ソフトケース"), ("a hard carrying case", "ハードケース"),
    ("a battery charger", "充電器"), ("a rechargeable camera battery", "バッテリー"), ("cables and cords", "ケーブル"),
    ("an AC power adapter", "アダプター"), ("a remote control", "リモコン"), ("a cardboard retail box", "元箱"),
    ("a product box and packaging", "元箱"), ("a camera strap", "ストラップ"), ("a tripod", "三脚"),
    # 本体（付属品ではない）
    ("a camcorder", None), ("a digital camera", None), ("a film camera", None), ("a camera lens", None), ("a wristwatch", None),
    ("a guitar effects pedal", None), ("a fishing reel", None), ("headphones", None), ("a portable audio player", None),
    ("an LCD screen showing a picture", None), ("a close-up of a scratch or a label", None), ("an instruction manual or paper", None),
]
_model = None


def _load():
    global _model
    if _model is None:
        from transformers import CLIPModel, CLIPProcessor
        name = "openai/clip-vit-base-patch32"
        _model = (CLIPModel.from_pretrained(name), CLIPProcessor.from_pretrained(name))
    return _model


def _img(url):
    from PIL import Image
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        im = Image.open(io.BytesIO(r.read())).convert("RGB")
    im.thumbnail((448, 448))
    return im


def detect(urls, min_p=0.45, max_photos=12):
    import torch
    m, proc = _load()
    texts = ["a photo of " + t for t, _ in LABELS]
    found, per = [], []
    for u in list(urls or [])[:max_photos]:
        try:
            im = _img(u)
        except Exception as e:
            per.append({"写真": u, "エラー": str(e)[:80]})
            continue
        with torch.no_grad():
            inp = proc(text=texts, images=im, return_tensors="pt", padding=True)
            pr = m(**inp).logits_per_image.softmax(dim=1)[0].tolist()
        i = max(range(len(pr)), key=lambda j: pr[j])
        lab, ja = LABELS[i]
        per.append({"写真": u, "いちばん近い": lab, "確からしさ": round(pr[i], 2)})
        if ja and pr[i] >= min_p and ja not in found:
            found.append(ja)
    return {"付属品": found, "言葉": " ".join(found), "写真ごと": per}


if __name__ == "__main__":
    # 出品中の品のドライラン（読むだけ）：写真から付属品を見つけて、送料がいくら上がるかを出す
    from common import ROOT, Ebay, EbayError, jst, load_json, save_json, read_ledger, notify, settings, floor_price
    import judge
    kinds = load_json(os.path.join(ROOT, "data", "判定", "種類.json"), {})
    st = load_json(os.path.join(ROOT, "data", "判定", "送料表.json"), {})["FedEx"]
    scfg = settings()
    eb = Ebay()
    n = int(os.environ.get("PHOTO_ACC_N", "60"))
    only = [s for s in os.environ.get("PHOTO_ACC_SKU", "").split(",") if s]
    rows = [r for r in read_ledger() if r.get("状態") == "出品中" and r.get("offerId") and not r["SKU"].startswith("STK-")]
    if only:
        rows = [r for r in rows if r["SKU"] in only]
    rows = rows[:n]
    out = {"時刻": jst(), "見た": 0, "付属品あり": 0, "品": []}
    t0 = time.time()
    for r in rows:
        try:
            it = eb.inventory_item(r["SKU"])
            o = [x for x in eb.offers_of(r["SKU"]) if x.get("offerId") == r["offerId"]]
        except EbayError:
            continue
        k = kinds.get(str((o[0] if o else {}).get("categoryId") or ""))
        urls = (it.get("product") or {}).get("imageUrls") or []
        res = detect(urls)
        out["見た"] += 1
        row = {"SKU": r["SKU"], "タイトル": ((it.get("product") or {}).get("title") or "")[:70], "写真": len(urls), "付属品": res["付属品"],
               "写真ごと": [(p.get("いちばん近い"), p.get("確からしさ")) for p in res["写真ごと"]]}
        if res["付属品"] and isinstance(k, dict) and k.get("箱"):
            out["付属品あり"] += 1
            w, bx, got = judge.acc_pack(k["重さ_g"], k["箱"], res["言葉"])
            new = judge.ship_fedex(w, bx, st)
            old = int(float(r.get("出品時の海外送料(円)") or 0))
            if new and new > old:
                r2 = dict(r, **{"出品時の海外送料(円)": str(new)})
                row.update(送料_前=old, 送料_後=new, 売値=r.get("売値(ドル)"), 最低利益の値段_後=floor_price(r2, scfg))
        out["品"].append(row)
    out["かかった秒"] = round(time.time() - t0)
    save_json(os.path.join(ROOT, "data", "判定", "写真の付属品.json"), out)
    msg = "【写真の付属品（ドライラン）】%s 見た %d品・写真に付属品 %d品・%d秒" % (jst(), out["見た"], out["付属品あり"], out["かかった秒"])
    print(msg)
    notify(msg)
