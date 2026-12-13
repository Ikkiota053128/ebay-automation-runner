"""出品中の品の項目の点検（読むだけ）。12/05 08:43 オーナー「Brand・Modelここも確認して！この欄出品中の商品すべて埋めたか確認して！数字で出して」
- 台帳の出品中の品（offerId あり・STK- を除く）の在庫の品（inventory_item）をまとめて読み（25品ずつ）、
  Brand・Model・MPN が「本当の値／Does not apply／空」のどれかを数える。項目の数と NA の数も数える。
- 結果：data/判定/項目の点検.json"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, read_ledger, save_json
eb = Ebay()
rows = [r for r in read_ledger() if r.get("状態") == "出品中" and r.get("offerId") and not r["SKU"].startswith("STK-")]
skus = [r["SKU"] for r in rows]
KEYS = ("Brand", "Model", "MPN")
out = {"時刻": jst(), "出品中": len(skus), "読めた": 0, "読めない": [], "欄": {k: {"本当の値": 0, "NA": 0, "空": 0} for k in KEYS},
       "NAか空の品": {k: [] for k in KEYS}, "項目の数_真ん中": 0, "NAの数_真ん中": 0, "NAが0の品": 0}
nums, nas = [], []
for i in range(0, len(skus), 25):
    part = skus[i:i + 25]
    try:
        _, res = eb.call("POST", "/sell/inventory/v1/bulk_get_inventory_item", {"requests": [{"sku": s} for s in part]})
    except EbayError as e:
        out["読めない"] += [{"SKU": s, "エラー": err_text(e)[:200]} for s in part]
        continue
    for x in (res or {}).get("responses") or []:
        s = x.get("sku")
        it = x.get("inventoryItem") or {}
        if not it:
            out["読めない"].append({"SKU": s, "エラー": json.dumps(x.get("errors") or "")[:200]})
            continue
        out["読めた"] += 1
        a = (it.get("product") or {}).get("aspects") or {}
        for k in KEYS:
            v = [y for y in (a.get(k) or []) if y]
            kind = "空" if not v else ("NA" if all(y.lower() in ("does not apply", "na", "n/a", "unbranded") for y in v) else "本当の値")
            out["欄"][k][kind] += 1
            if kind != "本当の値":
                out["NAか空の品"][k].append({"SKU": s, "値": v, "タイトル": (it.get("product") or {}).get("title", "")[:70]})
        nums.append(len(a))
        n_na = sum(1 for v in a.values() if v == ["Does not apply"])
        nas.append(n_na)
        out["NAが0の品"] += (n_na == 0)
        for k, v in a.items():   # 12/13：残っている NA の欄（eBay が必ず要る欄で、本当の値が分からないもの）
            if v and all(str(y).strip().lower() in ("does not apply", "n/a", "na", "not applicable") for y in v):
                out.setdefault("残るNA", []).append({"SKU": s, "欄": k, "タイトル": (it.get("product") or {}).get("title", "")[:60]})
nums.sort(); nas.sort()
if nums:
    out["項目の数_真ん中"] = nums[len(nums) // 2]
    out["NAの数_真ん中"] = nas[len(nas) // 2]
save_json(os.path.join(ROOT, "data", "判定", "項目の点検.json"), out)
print(json.dumps({k: out[k] for k in ("出品中", "読めた", "欄", "項目の数_真ん中", "NAの数_真ん中", "NAが0の品") if k in out}, ensure_ascii=False))
