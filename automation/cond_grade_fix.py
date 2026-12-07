"""出品中の中古品の状態（condition）を、仕入れ先の状態の表示に合わせる（良く書いている品だけ下げる・上げはしない）。
12/08 04:22 オーナー「状態も合わせて」。目立った傷なし→Used - Excellent／やや傷→Very Good／傷あり・使用感→Good。
カテゴリで使えない状態は、それより悪い側でいちばん近い状態に（judge_list_rules.fit_cond）。
CG_LIVE=1 で本番・CG_LIMIT 件まで（はじめ20）。結果：data/判定/状態の合わせ.json"""
import glob, os, sys, time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, read_ledger, notify
import cond_note
from judge_list_rules import cond_grade, allowed_conds, fit_cond, COND_NAME

NUM = {"USED_EXCELLENT": 3000, "USED_VERY_GOOD": 4000, "USED_GOOD": 5000, "USED_ACCEPTABLE": 6000}
live = os.environ.get("CG_LIVE") == "1"
limit = int(os.environ.get("CG_LIMIT") or 20)
eb = Ebay()
DESC = {}
for f in glob.glob(os.path.join(ROOT, "data", "判定", "仕入れ先の説明_*.json")):
    DESC.update(load_json(f, {}))
RP = os.path.join(ROOT, "data", "判定", "状態の合わせ.json")
res = load_json(RP, {"済み": {}})
if os.environ.get("CG_RESET") == "1":
    res["済み"] = {}
WHY = {}
out = {"時刻": jst(), "本番": live, "変えた": [], "予定": [], "失敗": [], "見た": 0, "読めない": 0, "そのまま": 0}
t_end = time.time() + 60 * float(os.environ.get("CG_MIN", 35))
rows = [r for r in read_ledger() if r.get("状態") == "出品中" and r.get("offerId") and not r["SKU"].startswith("STK-") and not res["済み"].get(r["SKU"])]
n = 0
for r in rows:
    if time.time() > t_end or n >= limit:
        break
    s = r["SKU"]
    d = DESC.get(s) or {}
    src = str(d.get("説明") or "") if isinstance(d, dict) else str(d)
    if len(src) < 5:
        src = cond_note.source_text({"url": r.get("仕入元URL", "")})
    if len(src) < 5:
        out["読めない"] += 1
        continue
    out["見た"] += 1
    g = cond_grade(src)
    try:
        it = eb.inventory_item(s)
        cur = it.get("condition") or ""
        c0 = NUM.get(cur)
        if not g or not c0 or g <= c0:
            res["済み"][s] = jst()
            out["そのまま"] += 1
            k = "仕入れ先に状態の表示なし" if not g else ("今の状態が中古の段階でない（%s）" % cur if not c0 else "今の状態のままでよい")
            WHY[k] = WHY.get(k, 0) + 1
            continue
        _, o = eb.call("GET", "/sell/inventory/v1/offer/" + r["offerId"])
        want = fit_cond(g, allowed_conds(eb, o.get("categoryId")))
        if want <= c0 or want not in COND_NAME:
            res["済み"][s] = jst()
            out["そのまま"] += 1
            k = "カテゴリ %s で使える状態が %s だけ" % (o.get("categoryId"), sorted(allowed_conds(eb, o.get("categoryId")) or []))
            WHY[k] = WHY.get(k, 0) + 1
            continue
        plan = {"SKU": s, "出品ID": r.get("eBayの出品ID"), "前": cur, "後": COND_NAME[want]}
        n += 1
        if not live:
            out["予定"].append(plan)
            continue
        body = {k: v for k, v in it.items() if k in ("product", "condition", "conditionDescription", "conditionDescriptors", "availability", "packageWeightAndSize", "locale")}
        body["condition"] = COND_NAME[want]
        pw = body.get("packageWeightAndSize") or {}
        if pw and not float((pw.get("weight") or {}).get("value") or 0) > 0:
            body.pop("packageWeightAndSize", None)
        for _t in range(4):
            try:
                eb.call("PUT", "/sell/inventory/v1/inventory_item/" + urllib.parse.quote(s, safe=""), body, headers={"Content-Language": "en-US"})
                break
            except EbayError as e:
                msg = err_text(e)
                asp = (body.get("product") or {}).get("aspects") or {}
                bad = [k for k in list(asp) if k in msg and asp.get(k) == ["Does not apply"]]
                if not bad or _t == 3:
                    raise
                for k in bad:
                    asp.pop(k, None)
        if (eb.inventory_item(s).get("condition") or "") != COND_NAME[want]:
            raise EbayError(0, {"raw": "読み直したら状態が変わっていない"})
        res["済み"][s] = jst()
        out["変えた"].append(plan)
    except EbayError as e:
        out["失敗"].append({"SKU": s, "エラー": err_text(e)[:400]})
    time.sleep(0.2)
out["そのままの理由"] = WHY
save_json(RP, dict(res, 最後=out))
msg = "【状態の合わせ】%s %s 変えた %d品・予定 %d品・そのまま %d品・失敗 %d品・読めない %d品" % (
    jst(), "本番" if live else "ドライラン", len(out["変えた"]), len(out["予定"]), out["そのまま"], len(out["失敗"]), out["読めない"])
print(msg, out["失敗"][:3])
if live:
    notify(msg)
