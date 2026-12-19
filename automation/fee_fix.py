"""出品中の品の台帳の手数料率から、広告の見込み 2.2% を外す（12/19 18:12 オーナー「全てやって」・広告は eBay に止められている）。
手数料率 0.1742 → common.list_fee(0.1742)（店の設定 広告_売値に対する割合 が 0 なら 0.1522）。値段は変えない（フロアだけ下がる）。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import read_ledger, save_ledger, list_fee, num, jst
new = list_fee(0.1742)
rows = []
for r in read_ledger():
    f = num(r.get("手数料率"))
    if r.get("状態") in ("出品中", "在庫ゼロ") and f is not None and abs(f - 0.1742) < 0.0005 and new < 0.1742:
        rows.append({"SKU": r["SKU"], "手数料率": str(new)})
if rows:
    save_ledger(rows, ["手数料率"], "広告を外す")
print(jst(), "手数料率を", new, "にした品", len(rows))
