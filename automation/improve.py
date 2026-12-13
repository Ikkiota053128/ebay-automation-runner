"""出品の改善案（毎日 日本時間 6:17・読むだけ・eBay は変えない）。12/13 15:58 オーナー「全て取り入れて」（zaiko の指示書）。
出品から14日以上で、直近30日の閲覧が10回未満の品について、見つけた弱いところと直し方の案を出す：
タイトルが80文字に遠い・項目（Item specifics）が少ない・写真が少ない・最安の競合より高い・ウォッチ0。直すのはオーナーが言ってから。"""
import datetime as dt, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, jst, num, read_ledger, load_json, save_json, notify, write_run, mark_started, is_target, now
from shop_stats import watches, views30

NAME = "改善案"


def main():
    mark_started(NAME)
    eb = Ebay()
    today = now().date()
    rows = []
    for r in read_ledger():
        if not (is_target(r) and r.get("状態") == "出品中" and r.get("eBayの出品ID")):
            continue
        try:
            d = dt.date.fromisoformat((r.get("出品日") or "")[:10].replace("/", "-"))
        except ValueError:
            continue
        if (today - d).days >= 14:
            rows.append(r)
    v = views30(eb, [r["eBayの出品ID"] for r in rows])
    w = watches(eb)
    rows = [r for r in rows if v.get(r["eBayの出品ID"], 0) < 10]
    # 最新の値段の調整の記録から、最安の競合との差
    import glob
    pa = sorted(glob.glob(os.path.join(ROOT, "data", "値段の調整", "2026*.json")))
    comp = {}
    if pa:
        for a in load_json(pa[-1], {}).get("案", []):
            comp[a.get("SKU")] = a
    out = []
    for i in range(0, len(rows), 25):
        part = rows[i:i + 25]
        try:
            _, res = eb.call("POST", "/sell/inventory/v1/bulk_get_inventory_item", {"requests": [{"sku": r["SKU"]} for r in part]})
        except EbayError:
            continue
        its = {x.get("sku"): (x.get("inventoryItem") or {}) for x in (res or {}).get("responses") or []}
        for r in part:
            p = (its.get(r["SKU"]) or {}).get("product") or {}
            t = p.get("title") or r.get("タイトル") or ""
            asp = {k: x for k, x in (p.get("aspects") or {}).items() if x and x != ["Does not apply"]}
            ph = len(p.get("imageUrls") or [])
            tips = []
            if len(t) < 72:
                tips.append("タイトル %d文字→80文字に近づける" % len(t))
            if len(asp) < 8:
                tips.append("項目が%d個（本当の値を足す）" % len(asp))
            if ph < 5:
                tips.append("写真%d枚（仕入れ先の写真を足す）" % ph)
            c = comp.get(r["SKU"]) or {}
            if "最低利益" in str(c.get("判定")) + str(c.get("競合")) or "止まっ" in str(c.get("判定")) + str(c.get("競合")):
                tips.append("値段が最低利益で止まり最安に勝てない")
            if not w.get(r["eBayの出品ID"], 0):
                tips.append("ウォッチ0")
            out.append({"SKU": r["SKU"], "閲覧30日": v.get(r["eBayの出品ID"], 0), "出品日": r.get("出品日", "")[:10], "売値$": num(r.get("売値(ドル)")),
                        "タイトル": t[:80], "直す案": tips})
    out.sort(key=lambda x: (x["閲覧30日"], -len(x["直す案"])))
    save_json(os.path.join(ROOT, "data", "判定", "改善案.json"), {"時刻": jst(), "品": out})
    from collections import Counter
    cnt = Counter(t.split(" ")[0].split("→")[0] for x in out for t in x["直す案"])
    lines = ["%s 閲覧%d：%s" % (x["SKU"], x["閲覧30日"], "・".join(x["直す案"]) or "目立つ弱点なし") for x in out[:15]]
    notify("【出品の改善案】%s 出品14日以上・閲覧10回未満 %d品（直すのはオーナーが言ってから）\nよくある弱点：%s\n%s" % (
        jst(), len(out), "・".join("%s %d" % kv for kv in cnt.most_common(5)), "\n".join(lines)))
    write_run(NAME, True, len(out), 0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
