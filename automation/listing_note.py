"""出品したときの記録（12/18 オーナー「在庫の欄に毎回出品した際どのような利益、利益率、発送方法、ebayのどのあたりに出したか記載して！」）
data/判定/出品時の記録.json に SKU ごとに残す。読むだけの記録（値段は変えない）。"""
import os
from common import load_json, save_json

ROOT = os.environ.get("LEDGER_ROOT", ".")
P = os.path.join(ROOT, "data", "判定", "出品時の記録.json")


def place(price, comps, n=None):
    """競合（送料込みの合計）の中で何番目に出したか"""
    ps = sorted(float(c[0] if isinstance(c, (list, tuple)) else c) for c in (comps or []) if c)
    if not price or not ps:
        return "競合なし"
    k = sum(1 for c in ps if c < price - 0.005) + 1
    tot = max(n or 0, len(ps))
    if k > len(ps) and tot > len(ps):
        return "%d番目より下（%d品中）" % (len(ps), tot)
    return ("最安" if k == 1 else "%d番目" % k) + "（%d品中）" % tot


def make(x):
    price = x.get("値段")
    comps = x.get("競合") or []
    import datetime as _d
    t = x.get("時刻") or _d.datetime.now(_d.timezone(_d.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M JST")
    return {"時刻": t, "売値_合計": price, "利益": x.get("利益"),
            "利益率": round(x["利益率"] * 100, 1) if isinstance(x.get("利益率"), (int, float)) else None,
            "フロア": x.get("フロア"), "送料見積": x.get("送料"),
            "発送": "アメリカ：eBay SpeedPAK（送料 $5.99 を別にもらう）／ほかの国：FedEx International Economy（送料無料）",
            "位置": place(price, comps, x.get("競合の数")),
            "決め方": x.get("値段の決め方"),
            "競合の最安": min((c[0] for c in comps), default=None),
            "新品の最安": x.get("新品の最安")}


def record(results):
    d = load_json(P, {}) or {}
    n = 0
    for x in results:
        s = x.get("SKU")
        if s and s not in d:
            d[s] = make(x); n += 1
    if n:
        save_json(P, d)
    return n
