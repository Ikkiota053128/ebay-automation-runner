"""為替を毎日読む・利益率の上限・$xx.99 を入れたら、出品中の値段がどう変わるかの下見（読むだけ・eBay は変えない）。
12/13 15:58 オーナー「全て取り入れて」。入れるかはオーナーが下見を見て決める（店の設定 値付けの式_第5章 の 為替は毎日読んだ値・利益率の上限・値段を99にそろえる）。"""
import copy, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, jst, num, read_ledger, settings, floor_price, price_at_rate, tidy_price, load_json, save_json, notify, is_target


def main():
    cfg = settings()
    new = copy.deepcopy(cfg)
    f = new.setdefault("値付けの式_第5章", {})
    f.update({"為替は毎日読んだ値": True, "利益率の上限": f.get("利益率の上限") or 0.25, "値段を99にそろえる": True})
    fx = load_json(os.path.join(ROOT, "data", "為替.json"), {})
    rows = [r for r in read_ledger() if is_target(r) and r.get("状態") == "出品中"]
    up, down, same, nof = [], [], 0, 0
    for r in rows:
        p = num(r.get("売値(ドル)")) or 0
        fp0, fp1 = floor_price(r, cfg), floor_price(r, new)
        if not fp1 or not p:
            nof += 1
            continue
        cap = price_at_rate(r, new, f["利益率の上限"])
        target = p
        if p < fp1:
            target = fp1
        elif cap and cap >= fp1 and p > cap + 0.5:
            target = cap
        target = tidy_price(target, fp1, cap, new)
        if target > p + 0.01:
            up.append((r["SKU"], p, target, fp0, fp1))
        elif target < p - 0.01:
            down.append((r["SKU"], p, target, fp0, fp1))
        else:
            same += 1
    big_down = [d for d in down if d[2] < d[1] * 0.97]
    out = {"時刻": jst(), "為替": {"今の値": fx.get("今の値"), "使う値": fx.get("使う値"), "今までの値": cfg.get("値付けの式_第5章", {}).get("為替_円per米ドル")},
           "出品中": len(rows), "上がる": len(up), "下がる": len(down), "そのうち3%より大きく下がる": len(big_down), "変わらない": same, "式が出せない": nof,
           "上がる品": up[:50], "下がる品": down[:80]}
    save_json(os.path.join(ROOT, "data", "値段の調整", "為替と上限の下見.json"), out)
    print({k: v for k, v in out.items() if not isinstance(v, list)})
    return 0


if __name__ == "__main__":
    sys.exit(main())
