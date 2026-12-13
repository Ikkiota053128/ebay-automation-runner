"""売れそうな品の一覧（毎日 日本時間 21:07・読むだけ）。12/13 15:58 オーナー「全て取り入れて」（zaiko の指示書）。
点数 = ウォッチ×10 + 直近30日の閲覧 + 返事待ちのオファー×20。上位50品を data/判定/売れそう.json と Discord に出す。
在庫ゼロの品には、代わりの仕入れ先の候補（楽天・Yahoo!ショッピング・同じ型番・元の仕入値に近い品）を付ける。
付け替えはしない（11/24 の香水の事故のため・人が同じ品か確かめて買う）。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, jst, num, read_ledger, save_json, notify, write_run, mark_started, is_target
from shop_stats import watches, views30, offers

NAME = "売れそう"


def main():
    mark_started(NAME)
    eb = Ebay()
    rows = [r for r in read_ledger() if is_target(r) and r.get("状態") in ("出品中", "在庫ゼロ") and r.get("eBayの出品ID")]
    w = watches(eb)
    v = views30(eb, [r["eBayの出品ID"] for r in rows])
    o = offers(eb)
    items = []
    for r in rows:
        lid = r["eBayの出品ID"]
        sc = w.get(lid, 0) * 10 + v.get(lid, 0) + o.get(lid, 0) * 20
        if sc <= 0:
            continue
        items.append({"SKU": r["SKU"], "出品ID": lid, "状態": r["状態"], "点数": sc, "ウォッチ": w.get(lid, 0), "閲覧30日": v.get(lid, 0),
                      "オファー": o.get(lid, 0), "売値$": num(r.get("売値(ドル)")), "タイトル": (r.get("タイトル") or "")[:70]})
    items.sort(key=lambda x: -x["点数"])
    top = items[:50]
    from stock_watch import alt_sources
    by = {r["SKU"]: r for r in rows}
    for x in top:
        if x["状態"] == "在庫ゼロ":
            x["代わりの仕入れ先"] = alt_sources(by[x["SKU"]]).strip()
    save_json(os.path.join(ROOT, "data", "判定", "売れそう.json"), {"時刻": jst(), "上位": top, "点数のある品": len(items)})
    lines = ["%s %s 点%d（👀%d・閲覧%d・オファー%d）$%s %s%s" % (x["SKU"], "⚠在庫ゼロ" if x["状態"] == "在庫ゼロ" else "", x["点数"], x["ウォッチ"], x["閲覧30日"], x["オファー"],
                                                     x["売値$"], x["タイトル"][:40], ("\n  " + x["代わりの仕入れ先"][:300]) if x.get("代わりの仕入れ先") else "") for x in top[:20]]
    notify("【売れそうな品】%s 上位%d品（点数＝ウォッチ×10＋閲覧＋オファー×20）\n%s" % (jst(), len(top), "\n".join(lines)))
    write_run(NAME, True, len(top), 0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
