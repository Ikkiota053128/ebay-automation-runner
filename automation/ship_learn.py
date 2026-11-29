"""発送した実際の送料で、種類の箱と重さを直す（教科書の経理の「ズレ」の考え方）。11/30 07:43 オーナー「全てやって！」。
- 記録：オーナーが発送したら「SKU 送料 ○円」と言う → Claude が data/答え/ に {"種類": "実際の送料", "SKU": …, "円": …}
  → 受注の通知が data/経理/実際の送料.csv に1行（見積の送料・実際の送料・種類）。
- 直し方：種類ごとに「実際 ÷ 見積」の真ん中が 1.15 以上（3件以上）なら、その種類の箱を2cmずつ大きくして、見積が実際に届くまで直す（上げるだけ・下げない・+20cmまで）。
  数字は 時刻表 送料の学び（件数・割合）。直したら data/判定/種類.json を保存して Discord で知らせる。
- 実際の送料が見積より安い種類は、何もしない（赤字にならない側なので、下げるのはオーナーが決める）。"""
import csv, os, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, jst, load_json, save_json, notify, timetable, num
import judge

tt = timetable("送料の学び") or {}
min_n, min_r = int(tt.get("最低件数", 3)), float(tt.get("直す割合", 1.15))
fp = os.path.join(ROOT, "data", "経理", "実際の送料.csv")
kp = os.path.join(ROOT, "data", "判定", "種類.json")
st = load_json(os.path.join(ROOT, "data", "判定", "送料表.json"), {})["FedEx"]
kinds = load_json(kp, {})
rows = list(csv.DictReader(open(fp, encoding="utf-8"))) if os.path.exists(fp) else []
by = {}
for r in rows:
    est, act = num(r.get("見積の送料(円)")), num(r.get("実際の送料(円)"))
    if est and act and r.get("種類"):
        by.setdefault(r["種類"], []).append(act / est)
out = {"時刻": jst(), "記録": len(rows), "種類ごと": {}, "直した": []}
for name, rs in by.items():
    med = statistics.median(rs)
    out["種類ごと"][name] = {"件数": len(rs), "実際÷見積の真ん中": round(med, 2)}
    if len(rs) < min_n or med < min_r:
        continue
    ks = [k for k, v in kinds.items() if isinstance(v, dict) and v.get("名前") == name and v.get("箱")]
    if not ks:
        continue
    v = kinds[ks[0]]
    base = judge.ship_fedex(v["重さ_g"], v["箱"], st)
    l, wd, h = judge.box3(v["箱"])
    nb = v["箱"]
    for step in range(1, 11):
        nb = "%dx%dx%d" % (l + 2 * step, wd + 2 * step, h + 2 * step)
        if (judge.ship_fedex(v["重さ_g"], nb, st) or 0) >= base * med:
            break
    for k in ks:
        kinds[k]["箱"] = nb
        kinds[k]["箱の直し"] = "%s 実際の送料 %d件で 実際÷見積 %.2f → %s→%s（ship_learn）" % (jst(), len(rs), med, v["箱"], nb)
    out["直した"].append({"種類": name, "箱_前": v["箱"], "箱_後": nb, "件数": len(rs), "割合": round(med, 2)})
if out["直した"]:
    save_json(kp, kinds)
save_json(os.path.join(ROOT, "data", "経理", "送料の学び.json"), out)
msg = "【送料の学び】%s 実際の送料の記録 %d件・%s" % (jst(), len(rows), ("直した種類：" + "・".join("%s %s→%s" % (x["種類"], x["箱_前"], x["箱_後"]) for x in out["直した"])) if out["直した"] else "直す種類なし")
print(msg)
if out["直した"]:
    notify(msg)
