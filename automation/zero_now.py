"""確かめ済みの売り切れの品を、すぐ在庫0にする（手で動かす）。12/01 08:51 オーナー「OK」。
- 対象：ZERO_SKU（カンマ区切り）。台帳で「出品中」の品だけ。
- 在庫0 → 読み直して0を確かめた品だけ、台帳を「在庫ゼロ」にする（5章）。"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import Ebay, EbayError, err_text, jst, read_ledger, save_ledger, notify

skus = [s for s in os.environ.get("ZERO_SKU", "").split(",") if s]
rows = [r for r in read_ledger() if r["SKU"] in skus and r.get("状態") == "出品中"]
eb = Ebay()
res = eb.bulk_update([{"sku": r["SKU"], "shipToLocationAvailability": {"quantity": 0}} for r in rows]) if rows else {}
done, bad = [], []
for r in rows:
    okp, body = res.get(r["SKU"], (False, {}))
    if okp:
        try:
            q = eb.inventory_item(r["SKU"]).get("availability", {}).get("shipToLocationAvailability", {}).get("quantity")
            okp = q == 0
            body = body if okp else {"errors": [{"message": "読み直した在庫が %s" % q}]}
        except EbayError as e:
            okp, body = False, {"errors": [{"message": err_text(e)}]}
    if okp:
        r["状態"] = "在庫ゼロ"
        done.append(r)
    else:
        bad.append((r["SKU"], err_text(body) or json.dumps(body, ensure_ascii=False)[:800]))
if done:
    save_ledger(done, ["状態"], "在庫ゼロ_すぐ")
msg = "【在庫を0に（確かめ済み）】%s 対象 %d品・0にした %d品・失敗 %d品" % (jst(), len(rows), len(done), len(bad))
msg += "".join("\n失敗 %s：%s" % b for b in bad[:10])
print(msg)
notify(msg)
sys.exit(1 if bad else 0)
