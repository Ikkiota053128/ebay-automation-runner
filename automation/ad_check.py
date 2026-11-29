"""広告（プロモーテッド・売れたときだけ払う）の今の設定を読む（読むだけ・手で動かす）。11/29 17:04 オーナー「1やって」。
- キャンペーンの一覧（名前・状態・やり方・期間）。
- うちのキャンペーンの広告：何品に付いているか・広告率の分布・出品中で広告が無い品。
- eBay のおすすめの広告率（Recommendation API・出品IDごと）。
- 結果は data/判定/広告の確認.json。何も変えない。"""
import collections, json, os, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, save_json, read_ledger

eb = Ebay()
out = {"時刻": jst(), "キャンペーン": [], "エラー": []}
try:
    _, j = eb.call("GET", "/sell/marketing/v1/ad_campaign?limit=200")
    camps = j.get("campaigns", [])
except EbayError as e:
    camps = []
    out["エラー"].append("キャンペーン " + err_text(e)[:300])
live = {r["eBayの出品ID"]: r for r in read_ledger() if r.get("状態") == "出品中" and r.get("eBayの出品ID")}
ads_all = {}
for c in camps:
    row = {"名前": c.get("campaignName"), "状態": c.get("campaignStatus"), "やり方": (c.get("fundingStrategy") or {}).get("fundingModel"),
           "決まった率": (c.get("fundingStrategy") or {}).get("bidPercentage"), "始め": c.get("startDate"), "終わり": c.get("endDate"),
           "選び方": c.get("campaignCriterion") and "自動で選ぶ" or "品を選ぶ"}
    if c.get("campaignStatus") in ("RUNNING", "PAUSED", "SCHEDULED"):
        n, off = 0, 0
        while True:
            try:
                _, a = eb.call("GET", "/sell/marketing/v1/ad_campaign/%s/ad?limit=500&offset=%d" % (c["campaignId"], off))
            except EbayError as e:
                out["エラー"].append("広告 " + err_text(e)[:300])
                break
            for ad in a.get("ads", []):
                lid = str(ad.get("listingId") or "")
                ads_all[lid] = {"率": float(ad.get("bidPercentage") or 0), "状態": ad.get("adStatus"), "キャンペーン": c.get("campaignName")}
                n += 1
            off += 500
            if off >= int(a.get("total") or 0):
                break
        row["広告の数"] = n
    out["キャンペーン"].append(row)
on = [lid for lid in live if lid in ads_all]
rates = [ads_all[l]["率"] for l in on]
out["出品中"] = len(live)
out["広告がある出品中"] = len(on)
out["広告が無い出品中"] = len(live) - len(on)
out["広告率の分布"] = dict(collections.Counter("%.1f%%" % r for r in rates).most_common(10))
out["広告の状態"] = dict(collections.Counter(ads_all[l]["状態"] for l in on))
# eBay のおすすめの広告率
rec = {}
ids = list(live)
for i in range(0, len(ids), 500):
    try:
        _, r = eb.call("POST", "/sell/recommendation/v1/find?filter=" + "recommendationTypes:%7BAD%7D",
                       {"listingIds": ids[i:i + 500]}, headers={"X-EBAY-C-MARKETPLACE-ID": "EBAY_US"})
    except EbayError as e:
        out["エラー"].append("おすすめ " + err_text(e)[:300])
        break
    for x in r.get("listingRecommendations", []) or []:
        ad = (x.get("marketing") or {}).get("ad") or {}
        b = (ad.get("bidPercentages") or [{}])
        v = [float(y.get("value")) for y in b if y.get("basis") == "ITEM" and y.get("value")] or [float(y.get("value")) for y in b if y.get("value")]
        if v:
            rec[str(x.get("listingId"))] = v[0]
out["おすすめの率がある"] = len(rec)
if rec:
    rv = list(rec.values())
    out["おすすめの率"] = {"中央": statistics.median(rv), "最小": min(rv), "最大": max(rv),
                       "2.2%以下": sum(1 for v in rv if v <= 2.2), "2.2〜5%": sum(1 for v in rv if 2.2 < v <= 5), "5%超": sum(1 for v in rv if v > 5)}
    low = [l for l in on if l in rec and ads_all[l]["率"] < rec[l]]
    out["今の率がおすすめより低い"] = len(low)
out["品"] = {l: {"SKU": live[l]["SKU"], "売値": live[l].get("売値(ドル)"), "今の率": ads_all.get(l, {}).get("率"), "おすすめ": rec.get(l)} for l in live}
save_json(os.path.join(ROOT, "data", "判定", "広告の確認.json"), out)
print(json.dumps({k: v for k, v in out.items() if k != "品"}, ensure_ascii=False, indent=1))
