"""出品中の品の状態の説明（conditionDescription）に、仕入れ先に書いてある状態・不具合を英語で書き足す。
12/08 03:57 オーナー「ABC やって」：A＝Yahoo!ショッピングの店の状態の表示（中古（やや傷や汚れあり）など）、B＝不具合（表示不良・ボタンが反応しない・映り込み・エラーなど）。
- 仕入れ先の説明：メルカリ・ラクマは残した説明文、ほかは cond_note.source_text。店の決まり文句は外す（spec_audit.clean）。
- 書き足すだけ（今の文は消さない）。拾えた言葉だけを書き、無い事は書かない。
- 本体の働きに関わる不具合（電源・表示・撮影・ボタン・エラー・ジャンク）の品は「働きに関わる」として一覧にする（状態を変える・終えるはオーナーが決める）。
CF_LIVE=1 で本番・CF_LIMIT 件まで。結果：data/判定/状態の説明の書き足し.json"""
import glob, os, re, sys, time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, read_ledger, notify
import cond_note
from spec_audit_rules import clean

GRADE = [(r"中古（やや傷や汚れあり）", "Condition grade in the Japanese listing: used, some scratches or dirt (see photos)."),
         (r"中古（傷や汚れあり）", "Condition grade in the Japanese listing: used, scratches or dirt (see photos)."),
         (r"中古（目立った傷や汚れなし）|目立った傷や汚れなし", "Condition grade in the Japanese listing: used, no noticeable scratches or dirt."),
         (r"中古（全体的に状態が悪い）|全体的に状態が悪い", "Condition grade in the Japanese listing: used, overall poor condition (see photos).")]
# (日本語, 英語, 働きに関わる)
DEFECT = [(r"ファインダー[^。\n]{0,12}(表示不良|映らない|表示しません|見えない)", "Viewfinder does not display properly.", True),
          (r"(液晶|画面|モニター)[^。\n]{0,10}(縦線|横線|線が入)", "Lines appear on the LCD screen.", True),
          (r"(液晶|画面|モニター)[^。\n]{0,10}(表示不良|映らない|表示されない|映りません)", "LCD screen does not display properly.", True),
          (r"ボタン[^。\n]{0,10}(反応(いたし|し)?ません|反応しない|効かない|利かない)", "Some buttons do not respond.", True),
          (r"(映り込み|映りこみ)", "Spots or shadows appear in images.", True),
          (r"レンズ[^。\n]{0,6}(傷|キズ)", "Scratches on the lens.", False),
          (r"(エラー|ERROR|E\d{2})[^。\n]{0,10}(出|表示|発生)", "An error message appears.", True),
          (r"電源[^。\n]{0,6}(入りません|入らない|つかない|付かない)", "Does not power on.", True),
          (r"(動作不良|作動不良|不動)", "Malfunction reported in the Japanese listing.", True),
          (r"異音", "Makes an unusual noise.", True),
          (r"(ジャンク|部品取り)", "Sold as junk / for parts in the Japanese listing.", True),
          (r"電波受信[^。\n]{0,4}(未確認|しません|しない)", "Radio signal reception not confirmed.", False),
          (r"(ピント|フォーカス)[^。\n]{0,8}(合わない|合いません|不良)", "Focus does not work properly.", True),
          (r"(ズーム)[^。\n]{0,8}(動かない|しません|不良)", "Zoom does not work properly.", True),
          (r"(液晶|画面)[^。\n]{0,8}(焼け|ムラ|劣化|シミ)", "LCD has burn-in, unevenness or spots.", False),
          (r"(電池|バッテリー)[^。\n]{0,8}(液漏れ|膨張|劣化)", "Battery is worn, leaking or swollen.", False),
          (r"(ベタつき|ベタベタ|加水分解)", "Sticky surface (rubber/plastic degradation).", False)]
NEG = re.compile(r"(なし|ありません|ございません|無し|ない|問題なく|問題ありません|良好)")

live = os.environ.get("CF_LIVE") == "1"
# 書き足しのまちがいを外す（CF_REMOVE={"SKU": ["外す英文", ...]}）。12/08 04:20：仕入れ先の注意書き・宣伝の文の「ジャンク」「不動」などを不具合と読んでしまった品
REMOVE = __import__("json").loads(os.environ.get("CF_REMOVE") or "{}")
limit = int(os.environ.get("CF_LIMIT") or 20)
eb = Ebay()
DESC = {}
for f in glob.glob(os.path.join(ROOT, "data", "判定", "仕入れ先の説明_*.json")):
    DESC.update(load_json(f, {}))
RP = os.path.join(ROOT, "data", "判定", "状態の説明の書き足し.json")
res = load_json(RP, {"済み": {}})
if os.environ.get("CF_REMOVE"):
    pass
out = {"時刻": jst(), "本番": live, "書き足した": [], "予定": [], "働きに関わる": [], "失敗": [], "見た": 0, "読めない": 0}
CL = {"Content-Language": "en-US"}
t_end = time.time() + 60 * float(os.environ.get("CF_MIN", 35))
rows = [r for r in read_ledger() if r.get("状態") == "出品中" and r.get("offerId") and not r["SKU"].startswith("STK-") and not res["済み"].get(r["SKU"])]
if REMOVE:
    rows = []
    out["外した"] = []
    for s, notes in REMOVE.items():
        try:
            it = eb.inventory_item(s)
            cd = it.get("conditionDescription") or ""
            cd2 = cd
            for n in notes:
                cd2 = cd2.replace(" " + n, "").replace(n, "")
            cd2 = re.sub(r"\s*Notes from the Japanese listing:\s*$", "", cd2).strip()
            if cd2 == cd:
                continue
            body = {k: v for k, v in it.items() if k in ("product", "condition", "conditionDescription", "conditionDescriptors", "availability", "packageWeightAndSize", "locale")}
            body["conditionDescription"] = cd2
            pw = body.get("packageWeightAndSize") or {}
            if pw and not float((pw.get("weight") or {}).get("value") or 0) > 0:
                body.pop("packageWeightAndSize", None)
            asp = (body.get("product") or {}).get("aspects") or {}
            for k in [k for k in asp if re.search(r"Device Charging Range|FCC ID|Durability", k) and asp[k] == ["Does not apply"]]:
                asp.pop(k)
            eb.call("PUT", "/sell/inventory/v1/inventory_item/" + urllib.parse.quote(s, safe=""), body, headers={"Content-Language": "en-US"})
            chk = eb.inventory_item(s).get("conditionDescription") or ""
            if any(n in chk for n in notes):
                raise EbayError(0, {"raw": "読み直したら外せていない"})
            out["外した"].append({"SKU": s, "外した": notes})
        except EbayError as e:
            out["失敗"].append({"SKU": s, "エラー": err_text(e)[:300]})
n_done = 0
for r in rows:
    if time.time() > t_end or n_done >= limit:
        break
    s, url = r["SKU"], r.get("仕入元URL", "")
    d = DESC.get(s) or {}
    src = str(d.get("説明") or "") if isinstance(d, dict) else str(d)
    if len(src) < 5:
        src = cond_note.source_text({"url": url})
    if len(src) < 5:
        out["読めない"] += 1
        continue
    out["見た"] += 1
    raw, src_c = src, clean(src)
    add, func = [], []
    for jp, en in GRADE:
        if re.search(jp, raw):
            add.append(en)
            break
    src_c = "\n".join(x for x in re.split(r"[。\n]", src_c) if not re.search(r"扱いとなります|お求めの方|購入しないで|ご遠慮|保証や初期不良|限定一品|お見逃し|競争は必至|予備モジュール|部品取りにいかが", x))
    for jp, en, fn in DEFECT:
        m = re.search(jp, src_c)
        if m and not NEG.search(src_c[m.end():m.end() + 6]):
            add.append(en)
            if fn:
                func.append(en)
    if not add:
        res["済み"][s] = jst()
        continue
    try:
        it = eb.inventory_item(s)
        cd = it.get("conditionDescription") or ""
        new = [a for a in add if a not in cd]
        if func:
            out["働きに関わる"].append({"SKU": s, "出品ID": r.get("eBayの出品ID"), "タイトル": (it.get("product") or {}).get("title", "")[:60],
                                     "不具合": func, "状態": it.get("condition"), "仕入れ先の文": re.sub(r"\s+", " ", src_c)[:300]})
        if not new:
            res["済み"][s] = jst()
            continue
        cd2 = (cd.rstrip() + " Notes from the Japanese listing: " + " ".join(new)).strip()[:1000]
        plan = {"SKU": s, "出品ID": r.get("eBayの出品ID"), "足す": new}
        n_done += 1
        if not live:
            out["予定"].append(plan)
            continue
        body = {k: v for k, v in it.items() if k in ("product", "condition", "conditionDescription", "conditionDescriptors", "availability", "packageWeightAndSize", "locale")}
        body["conditionDescription"] = cd2
        pw = body.get("packageWeightAndSize") or {}
        if pw and not float((pw.get("weight") or {}).get("value") or 0) > 0:
            pw.pop("weight", None)
            if not pw.get("dimensions") or not all(float(pw["dimensions"].get(k) or 0) > 0 for k in ("length", "width", "height")):
                body.pop("packageWeightAndSize", None)
        for _t in range(4):   # 受け付けない NA の欄（Device Charging Range など）は、その欄を外して送り直す
            try:
                eb.call("PUT", "/sell/inventory/v1/inventory_item/" + urllib.parse.quote(s, safe=""), body, headers=CL)
                break
            except EbayError as e:
                msg = err_text(e)
                asp = (body.get("product") or {}).get("aspects") or {}
                bad = [k for k in list(asp) if k in msg and asp.get(k) == ["Does not apply"]]
                if not bad or _t == 3:
                    raise
                for k in bad:
                    asp.pop(k, None)
        chk = eb.inventory_item(s).get("conditionDescription") or ""
        if not all(a in chk for a in new):
            raise EbayError(0, {"raw": "読み直したら書き足せていない"})
        res["済み"][s] = jst()
        out["書き足した"].append(plan)
    except EbayError as e:
        out["失敗"].append({"SKU": s, "エラー": err_text(e)[:400]})
    time.sleep(0.2)
save_json(RP, dict(res, 最後=out))
if REMOVE:
    save_json(RP, dict(res, 最後_外し=out))
    print("外した", out.get("外した"), "失敗", out["失敗"])
    sys.exit(0)
msg = "【状態の説明の書き足し】%s %s 書き足した %d品・予定 %d品・働きに関わる不具合 %d品・失敗 %d品・読めない %d品" % (
    jst(), "本番" if live else "ドライラン", len(out["書き足した"]), len(out["予定"]), len(out["働きに関わる"]), len(out["失敗"]), out["読めない"])
print(msg)
if live:
    notify(msg)
