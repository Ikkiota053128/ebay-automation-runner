"""店の数字（教科書 第10章・第12章：売上・利益を毎朝1枚で。売上＝露出×成約率×単価で切り分ける）。
11/29 17:48 オーナー「教科書の人のように売り上げ利益確認できるようにして」。読むだけ（eBay の何も変えない）。
- 注文：Fulfillment API（今月と先月・PT）。支払い済みだけ数える。キャンセルは件数だけ別に数える。買い手の欄は読まない・残さない（件数・金額・SKU だけ）。
- 見込みの利益：台帳の仕入値・送料・手数料率・関税率から（common.profit_yen）。基準以下の上乗せ（6%）は 2026-12-01 からの注文に入れる。
  台帳に無い品（GAS で出した前の品など）は「利益の見込みなし」として数だけ出す。実額は月次の締め（keiri）で置き換える。
- 露出・成約率：Analytics API traffic_report（日ごと）。直近7日と、その前の7日を比べる。
- 結果：Discord と data/経理/店の数字/YYYY-MM-DD.json。"""
import copy, datetime as dt, json, os, sys, urllib.parse
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, notify, read_ledger, settings, profit_yen, num

PT = ZoneInfo("America/Los_Angeles")
eb = Ebay()
cfg = settings()
cfg0 = copy.deepcopy(cfg)
cfg0.setdefault("値付けの式_第5章", {})["基準以下の上乗せ_率"] = 0
led = {r["SKU"]: r for r in read_ledger()}
by_id = {r.get("eBayの出品ID"): r for r in led.values() if r.get("eBayの出品ID")}   # SKU の無い注文は出品IDで台帳を引く
today = dt.datetime.now(PT).date()
m1 = today.replace(day=1)
m0 = (m1 - dt.timedelta(days=1)).replace(day=1)
out = {"時刻": jst(), "エラー": []}


def orders_since(d):
    since = dt.datetime.combine(d, dt.time(), PT).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    res, off = [], 0
    while True:
        try:
            _, j = eb.call("GET", "/sell/fulfillment/v1/order?filter=creationdate:%%5B%s..%%5D&limit=200&offset=%d" % (since, off))
        except EbayError as e:
            out["エラー"].append("注文 " + err_text(e)[:200])
            break
        res += j.get("orders", [])
        off += 200
        if off >= int(j.get("total") or 0):
            break
    return res


def summarize(orders, start, end):
    s = {"件数": 0, "品数": 0, "売上_ドル": 0.0, "見込みの利益_円": 0, "利益が出せた品": 0, "利益の見込みなし": 0, "キャンセル": 0, "SKU": []}
    for o in orders:
        t = dt.datetime.fromisoformat(o["creationDate"].replace("Z", "+00:00")).astimezone(PT).date()
        if not (start <= t < end):
            continue
        if (o.get("cancelStatus") or {}).get("cancelState") == "CANCELED":
            s["キャンセル"] += 1
            continue
        if o.get("orderPaymentStatus") not in ("PAID", "PARTIALLY_REFUNDED"):
            continue
        s["件数"] += 1
        s["売上_ドル"] += float(((o.get("pricingSummary") or {}).get("total") or {}).get("value") or 0)
        for li in o.get("lineItems", []):
            q = int(li.get("quantity") or 1)
            s["品数"] += q
            sku = li.get("sku") or ""
            s["SKU"].append(sku or "SKUなし")
            price = float((li.get("lineItemCost") or {}).get("value") or 0) / max(q, 1)
            row = led.get(sku) or by_id.get(str(li.get("legacyItemId") or ""))
            if row and not sku:
                s["SKU"][-1] = row["SKU"]
            try:
                py = profit_yen(price, row, cfg if t >= dt.date(2026, 12, 1) else cfg0) * q if row else None
            except Exception:
                py = None
            if py is None:
                s["利益の見込みなし"] += q
            else:
                s["見込みの利益_円"] += round(py)
                s["利益が出せた品"] += q
    s["売上_ドル"] = round(s["売上_ドル"], 2)
    s["平均単価_ドル"] = round(s["売上_ドル"] / s["件数"], 2) if s["件数"] else 0
    return s


orders = orders_since(min(m0, today - dt.timedelta(days=56)))
this_m = summarize(orders, m1, today + dt.timedelta(days=1))
same_days_last = summarize(orders, m0, m0 + (today - m1) + dt.timedelta(days=1))   # 先月の同じ日まで
last_m = summarize(orders, m0, m1)
y = today - dt.timedelta(days=1)
yday = summarize(orders, y, today)
out["直近28日"] = summarize(orders, today - dt.timedelta(days=28), today)   # 教科書 第12章の診断（4週と4週を比べる）
out["その前の28日"] = summarize(orders, today - dt.timedelta(days=56), today - dt.timedelta(days=28))
out.update({"今月": this_m, "先月の同じ日まで": same_days_last, "先月": last_m, "昨日": yday})

# 露出・成約率（Analytics の日ごとの数）
traffic = {}
try:
    rng = "[%s..%s]" % ((today - dt.timedelta(days=57)).strftime("%Y%m%d"), (today - dt.timedelta(days=1)).strftime("%Y%m%d"))
    q = urllib.parse.urlencode({"dimension": "DAY", "filter": "marketplace_ids:{EBAY_US},date_range:%s" % rng,
                                "metric": "LISTING_IMPRESSION_TOTAL,LISTING_VIEWS_TOTAL,TRANSACTION"})
    _, j = eb.call("GET", "/sell/analytics/v1/traffic_report?" + q, headers={"X-EBAY-C-MARKETPLACE-ID": "EBAY_US"})
    keys = [h.get("key") for h in (j.get("header") or {}).get("metrics", [])]
    for rec in j.get("records", []):
        d = str((rec.get("dimensionValues") or [{}])[0].get("value", ""))
        traffic[d] = {k: num((mv or {}).get("value")) or 0 for k, mv in zip(keys, rec.get("metricValues") or [])}
except EbayError as e:
    out["エラー"].append("露出 " + err_text(e)[:200])


def wk(a, b):
    ds = [(today - dt.timedelta(days=i)).strftime("%Y%m%d") for i in range(a, b)]
    imp = sum(traffic.get(d, {}).get("LISTING_IMPRESSION_TOTAL", 0) for d in ds)
    v = sum(traffic.get(d, {}).get("LISTING_VIEWS_TOTAL", 0) for d in ds)
    tr = sum(traffic.get(d, {}).get("TRANSACTION", 0) for d in ds)
    return {"表示": int(imp), "閲覧": int(v), "売れた": int(tr), "閲覧率_%": round(100 * v / imp, 2) if imp else 0, "成約率_%": round(100 * tr / v, 2) if v else 0}


out["直近7日"], out["その前の7日"] = wk(1, 8), wk(8, 15)
out["露出_直近28日"], out["露出_その前の28日"] = wk(1, 29), wk(29, 57)
out["露出_週ごと"] = [wk(1 + 7 * i, 8 + 7 * i) for i in range(8)][::-1]
live = [r for r in led.values() if r.get("状態") == "出品中"]
out["出品中"] = len(live)
out["在庫ゼロ"] = sum(1 for r in led.values() if r.get("状態") == "在庫ゼロ")


def pct(a, b):
    return ("%+d%%" % round(100 * (a - b) / b)) if b else "—"


a, b = out["直近7日"], out["その前の7日"]
# どこが壊れた（教科書 第12章：露出・成約率・単価のどれが落ちたか）
where = []
if b["表示"] and a["表示"] < b["表示"] * 0.8:
    where.append("露出（検索に出た数）が落ちた")
if b["閲覧"] and a["閲覧"] < b["閲覧"] * 0.8:
    where.append("閲覧が落ちた")
if b["成約率_%"] and a["成約率_%"] < b["成約率_%"] * 0.8:
    where.append("成約率が落ちた")
out["どこが落ちた"] = where
save_json(os.path.join(ROOT, "data", "経理", "店の数字", "%s.json" % today.isoformat()), out)

ym = lambda s: "%d件・売上 $%s・見込みの利益 %s円%s" % (s["件数"], format(s["売上_ドル"], ",.2f"), format(s["見込みの利益_円"], ","),
                                                ("（うち%d品は利益の見込みなし）" % s["利益の見込みなし"]) if s["利益の見込みなし"] else "")
rate = lambda s: ("・利益率 %.1f%%" % (100 * s["見込みの利益_円"] / (s["売上_ドル"] * 152))) if s["売上_ドル"] and not s["利益の見込みなし"] else ""
msg = ["【店の数字】%s（日付は PT）" % jst(),
       "■ 昨日（%s）：%s" % (y.strftime("%m/%d"), ym(yday)),
       "■ 今月（%d/1〜%s）：%s%s・平均単価 $%.2f" % (m1.month, today.strftime("%m/%d"), ym(this_m), rate(this_m), this_m["平均単価_ドル"]),
       "　先月の同じ日まで：%d件・売上 $%s（今月は %s）" % (same_days_last["件数"], format(same_days_last["売上_ドル"], ",.2f"), pct(this_m["売上_ドル"], same_days_last["売上_ドル"])),
       "■ 先月（%d月）：%s%s" % (m0.month, ym(last_m), rate(last_m)),
       "■ 売上の式（直近7日 ↔ その前の7日）",
       "　表示 %s（%s）→ 閲覧 %s（%s・閲覧率 %.2f%%）→ 売れた %d（成約率 %.2f%%）" % (format(a["表示"], ","), pct(a["表示"], b["表示"]), format(a["閲覧"], ","), pct(a["閲覧"], b["閲覧"]),
                                                                    a["閲覧率_%"], a["売れた"], a["成約率_%"]),
       "■ 出品中 %d品・在庫ゼロ %d品・今月のキャンセル %d件" % (out["出品中"], out["在庫ゼロ"], this_m["キャンセル"])]
if where:
    msg.append("■ 落ちたところ：" + "・".join(where))
if out["エラー"]:
    msg.append("（読めなかった：%s）" % " / ".join(out["エラー"])[:300])
msg.append("※利益は台帳の値での見込み。実額は月の締め（経理）で確定。")
print("\n".join(msg))
notify("\n".join(msg))
