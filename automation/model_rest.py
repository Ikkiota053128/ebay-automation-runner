"""反応が悪い型番を休ませる（12/10 12:37 オーナー「はい」・教科書 第3章「キーワードリストは育つもの」）。

- 型番リスト（GAS の写し＋追加.json）の型番ごとに、台帳のタイトルで「今までに出した回」を数える。
- 2回以上出していて、どの回も「反応なし」の型番を休ませる。反応なし＝
  ①閲覧の記録（data/判定/閲覧と売れ行き.json・30日）で閲覧0回・ウォッチ0、または
   記録の無い回（終えた品など）は、eBay の集計（Analytics traffic_report・直近90日）で閲覧0回（出品から14日以上の回だけ）、または
  ②出品から60日を超えても売れていない（今も出品中）。
  閲覧の記録が無く60日にも届かない回は「分からない」なので、その型番は休ませない。
- 売れた型番・兄弟の型番（売れた型番.json）・一度でも売れた型番は休ませない。
- 休ませた型番は90日で自動で戻す（もう一度だけ試す）。
- 結果：data/型番リスト/休ませる型番.json。「本番」が false の間は「候補」を書くだけ（地引網・判定は今までどおり）。
"""
import datetime as dt
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
from common import ROOT, Ebay, load_json, save_json, now, read_ledger, notify  # noqa: E402
import urllib.parse  # noqa: E402

P = os.path.join(ROOT, "data", "型番リスト", "休ませる型番.json")
DAYS_BACK, MIN_TIMES, UNSOLD_DAYS = 90, 2, 60


def k(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def main():
    cfg = load_json(P, {}) or {}
    live = bool(cfg.get("本番"))
    t = now()
    today = t.date()
    models = {}
    for m in (load_json(os.path.join(ROOT, "data", "型番リスト", "GASの写し.json"), {}) or {}).get("models", []):
        models.setdefault(k(m.get("model")), (m.get("maker"), m.get("model")))
    for a in load_json(os.path.join(ROOT, "data", "型番リスト", "追加.json"), []) or []:
        models.setdefault(k(a.get("model")), (a.get("maker"), a.get("model")))
    protect = set()
    for x in (load_json(os.path.join(ROOT, "data", "型番リスト", "売れた型番.json"), {}) or {}).get("型番", []):
        protect.add(k(x if isinstance(x, str) else (x.get("model") or x.get("型番"))))
    rows = [r for r in read_ledger() if not r["SKU"].startswith("STK-")]
    views = {x["SKU"]: x for x in (load_json(os.path.join(ROOT, "data", "判定", "閲覧と売れ行き.json"), {}) or {}).get("品", [])}
    titles = [(r, "|" + re.sub(r"[\-‐－]", "", (r.get("タイトル") or "").upper()) + "|") for r in rows]
    sold_titles = "|".join(tt for r, tt in titles if r.get("状態") == "売れた")
    rest = dict(cfg.get("型番", {}))
    for kk in list(rest):   # 90日たった型番は戻す
        if rest[kk].get("戻す日", "9999") <= today.isoformat():
            rest.pop(kk)
    # 先に、2回以上出した型番の回を集め、閲覧の記録が無い回の閲覧数を eBay の集計から読む
    pre = {}
    for kk, (maker, model) in models.items():
        if len(kk) < 4 or not re.search(r"\d", kk) or kk in protect or kk in rest:
            continue
        pat = re.compile(r"(?<![A-Z0-9])" + re.escape(re.sub(r"[\-‐－]", "", str(model).upper())) + r"(?![A-Z0-9])")
        if pat.search(sold_titles):
            continue
        hits = [r for r, tt in titles if pat.search(tt)]
        if len(hits) >= MIN_TIMES:
            pre[kk] = (maker, model, hits)
    need = sorted({r["eBayの出品ID"] for _, _, h in pre.values() for r in h if r["SKU"] not in views and r.get("eBayの出品ID")})
    v90, errs = {}, 0
    if need and os.environ.get("EBAY_REFRESH_TOKEN"):
        eb = Ebay()
        end = today - dt.timedelta(days=1)
        start = end - dt.timedelta(days=89)
        for i in range(0, len(need), 50):
            part = need[i:i + 50]
            flt = "marketplace_ids:{EBAY_US},date_range:[%s..%s],listing_ids:{%s}" % (start.strftime("%Y%m%d"), end.strftime("%Y%m%d"), "|".join(part))
            try:
                _, j = eb.call("GET", "/sell/analytics/v1/traffic_report?" + urllib.parse.urlencode({"dimension": "LISTING", "metric": "LISTING_VIEWS_TOTAL", "filter": flt}))
                got = {}
                for rec in j.get("records", []):
                    got[str((rec.get("dimensionValues") or [{}])[0].get("value", ""))] = int((rec.get("metricValues") or [{}])[0].get("value") or 0)
                for lid in part:
                    v90[lid] = got.get(lid, 0)   # 記録が返らない出品は閲覧0
            except Exception as e:
                errs += 1
                print("集計を読めなかった：", type(e).__name__, str(e)[:300])
    cands = {}
    for kk, (maker, model, hits) in pre.items():
        bad, why = 0, []
        for r in hits:
            v = views.get(r["SKU"])
            try:
                age = (today - dt.date.fromisoformat(r.get("出品日") or "")).days
            except ValueError:
                age = None
            if v and not v.get("閲覧") and not v.get("ウォッチ") and not v.get("売れた"):
                bad += 1; why.append("%s 閲覧0" % r["SKU"])
            elif not v and r.get("eBayの出品ID") in v90 and v90[r["eBayの出品ID"]] == 0 and age is not None and age >= 14:
                bad += 1; why.append("%s 90日で閲覧0" % r["SKU"])
            elif r.get("状態") == "出品中" and age is not None and age > UNSOLD_DAYS:
                bad += 1; why.append("%s %d日売れず" % (r["SKU"], age))
            else:
                break
        if bad == len(hits):
            cands[kk] = {"メーカー": maker, "型番": model, "回数": len(hits), "理由": "・".join(why[:6]),
                         "休み始め": today.isoformat(), "戻す日": (today + dt.timedelta(days=DAYS_BACK)).isoformat()}
    if live:
        rest.update(cands)
    out = dict(cfg, 本番=live, 型番=rest, 候補=cands, 最後=t.strftime("%Y-%m-%d %H:%M JST"),
               _決まり="2回以上出して、どの回も閲覧0・ウォッチ0か60日売れず→休ませる。90日で戻す。売れた型番・兄弟は外さない")
    save_json(P, out)
    msg = "【型番を休ませる】%s 2回以上出した型番 %d／新しく当てはまった型番 %d／休んでいる型番 %d／集計で読んだ回 %d（エラー %d）" % (
        "本番" if live else "ドライラン", len(pre), len(cands), len(rest), len(v90), errs)
    ex = "、".join("%s %s(%d回)" % (v["メーカー"], v["型番"], v["回数"]) for v in list(cands.values())[:15])
    print(msg); print(ex)
    for v in cands.values():
        print(v["メーカー"], v["型番"], v["回数"], v["理由"])
    notify(msg + ("\n" + ex if ex else ""))


if __name__ == "__main__":
    main()
