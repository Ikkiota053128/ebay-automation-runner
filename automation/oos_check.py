"""在庫切れのオプション（数0でも出品を終えない設定）が入っているかの点検（読むだけ）。12/11 16:26 オーナー「在庫ゼロ、再出品はアルゴリズム悪くなる？」"""
import os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from common import ROOT, Ebay, now, save_json
eb = Ebay()
x = eb.trading("GetUserPreferences", "<ShowOutOfStockControlPreference>true</ShowOutOfStockControlPreference>")
x = x if isinstance(x, str) else str(x)
m = re.search(r"<OutOfStockControlPreference>(\w+)</OutOfStockControlPreference>", x)
v = m.group(1) if m else "読めない"
save_json(os.path.join(ROOT, "data", "判定", "在庫切れのオプション.json"), {"時刻": now().strftime("%Y-%m-%d %H:%M JST"), "在庫切れのオプション": v})
print("【在庫切れのオプション】", v)
if not m:
    print(x[:1500])
