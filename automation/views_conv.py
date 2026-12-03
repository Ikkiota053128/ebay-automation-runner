"""閲覧が多いのに売れていない品を調べる（読むだけ）。12/03 19:12 オーナー「はい」。
出品中の全部の品の直近30日の表示・閲覧・売れた数（Analytics traffic_report・dimension LISTING）を読み、
ウォッチ数・値段の調整の最後の記録（競合の最安・最低利益の値段）・写真の数と合わせて data/判定/閲覧と売れ行き.json に書く。"""
import datetime as dt, glob, json, os, re, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, load_json, save_json, jst, now, read_ledger

eb = Ebay()
led = [r for r in read_ledger() if r.get("状態") == "出品中" and r.get("eBayの出品ID")]
end = now().date() - dt.timedelta(days=1)
start = end - dt.timedelta(days=29)
met = "LISTING_IMPRESSION_TOTAL,LISTING_VIEWS_TOTAL,TRANSACTION"
tr, errs = {}, []
ids = [r["eBayの出品ID"] for r in led]
for i in range(0, len(ids), 50):
    part = ids[i:i + 50]
    flt = "marketplace_ids:{EBAY_US},date_range:[%s..%s],listing_ids:{%s}" % (start.strftime("%Y%m%d"), end.strftime("%Y%m%d"), "|".join(part))
    try:
        _, j = eb.call("GET", "/sell/analytics/v1/traffic_report?" + urllib.parse.urlencode({"dimension": "LISTING", "metric": met, "filter": flt}))
        keys = [h.get("key") for h in (j.get("header") or {}).get("metrics", [])]
        for rec in j.get("records", []):
            lid = str((rec.get("dimensionValues") or [{}])[0].get("value", ""))
            tr[lid] = {k: int(float((mv or {}).get("value") or 0)) for k, mv in zip(keys, rec.get("metricValues") or [])}
    except EbayError as e:
        errs.append(err_text(e)[:300])
watch = (load_json(os.path.join(ROOT, "data", "判定", "ウォッチ数.json"), {}) or {}).get("数", {})
pa = sorted(glob.glob(os.path.join(ROOT, "data", "値段の調整", "2026*.json")))
plan = {p["SKU"]: p for p in (load_json(pa[-1], {}) if pa else {}).get("案", [])}
rows = []
for r in led:
    lid = r["eBayの出品ID"]
    t = tr.get(lid, {})
    p = plan.get(r["SKU"], {})
    m = re.search(r"競合(\d+)件・最安\$([\d.]+)", str(p.get("競合", "")))
    price = float(r.get("売値(ドル)") or 0)
    low = float(m.group(2)) if m else None
    rows.append({"SKU": r["SKU"], "タイトル": (r.get("タイトル") or "")[:70], "売値": price, "表示": t.get("LISTING_IMPRESSION_TOTAL", 0),
                 "閲覧": t.get("LISTING_VIEWS_TOTAL", 0), "売れた": t.get("TRANSACTION", 0), "ウォッチ": watch.get(lid, 0),
                 "競合の数": int(m.group(1)) if m else None, "競合の最安": low,
                 "最安との差_%": round(100 * (price - low) / low, 1) if low else None,
                 "最低利益の値段": p.get("最低利益$"), "最低利益で止まっている": bool(p.get("最低利益$") and price <= float(p["最低利益$"]) + 0.01),
                 "出品日": r.get("出品日") or "前から"})
rows.sort(key=lambda x: -x["閲覧"])
out = {"時刻": jst(), "期間": "%s〜%s（PT）" % (start, end), "出品中": len(rows), "エラー": errs, "品": rows}
save_json(os.path.join(ROOT, "data", "判定", "閲覧と売れ行き.json"), out)
print("done", len(rows), len(tr), errs[:1])
