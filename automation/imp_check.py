"""出品が見られる状態か点検する（読むだけ・12/16 17:34 オーナー「出品が当たっているか確認して！インプ数がめっちゃ弱い」）
1) eBay の集計（Analytics traffic_report）：出品中の品ごとの表示回数（インプレッション）・検索結果での表示・閲覧（直近7日）
2) 米国の買い手として検索（Browse）：タイトルの頭の言葉で検索して、うちの品が何番目に出るか（出ない＝検索に当たっていない）
3) 広告（Promoted Listings）のキャンペーンの状態・セラーのランク
結果は data/判定/表示の点検.json。eBay・台帳は変えない。"""
import datetime as dt, json, os, re, sys, csv, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, save_json, jst, now

eb = Ebay()
led = [r for r in csv.DictReader(open(os.path.join(ROOT, "台帳.csv"), encoding="utf-8")) if r["状態"] == "出品中"]
end = now().date()
start = end - dt.timedelta(days=6)
traffic, errs = {}, []
ids = [r["eBayの出品ID"] for r in led if r.get("eBayの出品ID")]
mets = "LISTING_IMPRESSION_TOTAL,LISTING_IMPRESSION_SEARCH_RESULTS_PAGE,LISTING_VIEWS_TOTAL"
for i in range(0, len(ids), 50):
    part = ids[i:i + 50]
    flt = "marketplace_ids:{EBAY_US},date_range:[%s..%s],listing_ids:{%s}" % (start.strftime("%Y%m%d"), end.strftime("%Y%m%d"), "|".join(part))
    try:
        _, j = eb.call("GET", "/sell/analytics/v1/traffic_report?" + urllib.parse.urlencode({"dimension": "LISTING", "metric": mets, "filter": flt}))
        keys = [h.get("key") for h in (j.get("header") or {}).get("metrics", [])]
        for rec in j.get("records", []):
            lid = str((rec.get("dimensionValues") or [{}])[0].get("value", ""))
            vals = [int((m or {}).get("value") or 0) for m in rec.get("metricValues") or []]
            traffic[lid] = dict(zip(keys or mets.split(","), vals))
    except EbayError as e:
        errs.append("traffic " + err_text(e)[:400])
        break

me = "ihdj_81"
rows = []
for r in led:
    lid = r["eBayの出品ID"]
    t = r["タイトル"]
    q = " ".join(re.sub(r"\b(Used|New|From|Japan|Figure|Multicolor|Prize)\b", " ", t).split()[:6])
    pos = None
    try:
        items = eb.browse(q, "buyingOptions:{FIXED_PRICE}", limit=100)
        for n, it in enumerate(items, 1):
            if str(it.get("legacyItemId", "")) == lid or (it.get("seller") or {}).get("username", "").lower() == me:
                pos = n
                break
        found = len(items)
    except EbayError as e:
        errs.append("browse " + err_text(e)[:200]); found = None
    tr = traffic.get(lid, {})
    rows.append({"SKU": r["SKU"], "タイトル": t, "出品日": r.get("出品日"), "売値": r["売値(ドル)"], "検索語": q, "検索の件数": found, "うちの順位": pos,
                 "表示": tr.get("LISTING_IMPRESSION_TOTAL", 0), "検索結果での表示": tr.get("LISTING_IMPRESSION_SEARCH_RESULTS_PAGE", 0),
                 "閲覧": tr.get("LISTING_VIEWS_TOTAL", 0)})

camps = []
try:
    _, j = eb.call("GET", "/sell/marketing/v1/ad_campaign?limit=50")
    camps = [{"名前": c.get("campaignName"), "状態": c.get("campaignStatus"), "種類": (c.get("fundingStrategy") or {}).get("fundingModel")} for c in j.get("campaigns", [])]
except EbayError as e:
    errs.append("ads " + err_text(e)[:300])
std = None
try:
    _, j = eb.call("GET", "/sell/analytics/v1/seller_standards_profile/PROGRAM_US/CURRENT")
    std = {"ランク": j.get("standardsLevel"), "評価の日": j.get("evaluationReason") or j.get("cycle", {}).get("evaluationDate")}
except EbayError as e:
    errs.append("std " + err_text(e)[:300])

out = {"時刻": jst(), "期間": "%s〜%s（PT）" % (start, end), "品": rows, "広告": camps, "セラーのランク": std, "エラー": errs}
save_json(os.path.join(ROOT, "data", "判定", "表示の点検.json"), out)
print("点検", len(rows), "品／エラー", len(errs), errs[:2])
