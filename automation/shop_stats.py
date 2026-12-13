"""出品中の品の数字をまとめて読む（読むだけ）。売れそうな品・改善案・管理画面が使う。
ウォッチ数（GetMyeBaySelling・6時間使い回す data/判定/ウォッチ数.json）、直近30日の閲覧数（Analytics traffic_report・6時間使い回す data/判定/閲覧数_30日.json）、
返事待ちのオファーの数（GetBestOffers）。買い手の情報は読まない。"""
import datetime as dt, os, re, sys, time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, load_json, save_json, jst, now


def watches(eb):
    wp = os.path.join(ROOT, "data", "判定", "ウォッチ数.json")
    w = load_json(wp, {})
    if w.get("t", 0) > time.time() - 6 * 3600 and w.get("数"):
        return w["数"]
    res = {}
    for page in range(1, 11):
        x = eb.trading("GetMyeBaySelling", "<ActiveList><Include>true</Include><Pagination><EntriesPerPage>200</EntriesPerPage><PageNumber>%d</PageNumber></Pagination></ActiveList>" % page)
        al = x.split("<ActiveList>", 1)[-1].split("</ActiveList>", 1)[0]
        for it in re.findall(r"<Item>(.*?)</Item>", al, re.S):
            iid = re.search(r"<ItemID>(\d+)</ItemID>", it)
            wc = re.search(r"<WatchCount>(\d+)</WatchCount>", it)
            if iid:
                res[iid.group(1)] = int(wc.group(1)) if wc else 0
        tp = re.search(r"<TotalNumberOfPages>(\d+)</TotalNumberOfPages>", al)
        if not tp or page >= int(tp.group(1)):
            break
    save_json(wp, {"t": time.time(), "時刻": jst(), "数": res})
    return res


def views30(eb, ids):
    vp = os.path.join(ROOT, "data", "判定", "閲覧数_30日.json")
    v = load_json(vp, {})
    if v.get("t", 0) > time.time() - 6 * 3600 and set(ids) <= set(v.get("数", {})):
        return v["数"]
    end = now().date() - dt.timedelta(days=1)
    start = end - dt.timedelta(days=29)
    res = {}
    ids = [i for i in ids if i]
    for i in range(0, len(ids), 50):
        part = ids[i:i + 50]
        flt = "marketplace_ids:{EBAY_US},date_range:[%s..%s],listing_ids:{%s}" % (start.strftime("%Y%m%d"), end.strftime("%Y%m%d"), "|".join(part))
        path = "/sell/analytics/v1/traffic_report?" + urllib.parse.urlencode({"dimension": "LISTING", "metric": "LISTING_VIEWS_TOTAL", "filter": flt})
        try:
            _, j = eb.call("GET", path)
            for rec in j.get("records", []):
                lid = str((rec.get("dimensionValues") or [{}])[0].get("value", ""))
                res[lid] = int((rec.get("metricValues") or [{}])[0].get("value") or 0)
            for lid in part:
                res.setdefault(lid, 0)
        except EbayError as e:
            print("閲覧数が読めない", err_text(e)[:150])
    save_json(vp, {"t": time.time(), "時刻": jst(), "期間": "%s〜%s PT" % (start, end), "数": res})
    return res


def offers(eb):
    res = {}
    try:
        x = eb.trading("GetBestOffers", "<BestOfferStatus>Active</BestOfferStatus><DetailLevel>ReturnAll</DetailLevel>")
        for ib in re.findall(r"<ItemBestOffers>(.*?)</ItemBestOffers>", x, re.S):
            iid = re.search(r"<ItemID>(\d+)</ItemID>", ib)
            if iid:
                res[iid.group(1)] = len(re.findall(r"<Status>Pending</Status>", ib))
    except Exception as e:
        print("オファーが読めない", str(e)[:150])
    return res
