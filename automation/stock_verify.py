"""在庫なしと読んだ品が、本当に売り切れかを確かめる（読むだけ・eBay は変えない）。12/01 08:04 オーナー「128品本当にちゃんと読めて、在庫ゼロか確認して！読めていないのに、読めないだけで、在庫ゼロにしていないかも確認して！」
- 対象：台帳で「出品中」なのに、在庫の監視の最後の記録が「ない」の品（STOCK_VERIFY_SKU で指定も可）。
- 1品ずつ仕入れ先をもう一度読み、どの根拠で「ない」になったかを分ける：
  楽天API／ページが無い（404）／ページのデータ（ld+json）が売り切れ／Yahoo!フリマのデータ（状態）／ページの文字だけ。
- ページの文字だけで「ない」の品は、同じページに「購入手続きへ・カートに入れる」もあるか（＝ほかの品の SOLD の文字を拾った疑い）も見る。
- 結果：data/判定/在庫なしの確かめ.json"""
import collections, glob, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, jst, load_json, save_json, read_ledger
import stock_watch as sw

led = {r["SKU"]: r for r in read_ledger()}
only = [s for s in os.environ.get("STOCK_VERIFY_SKU", "").split(",") if s]
if only:
    targets = only
else:
    last = {}
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "在庫の監視", "2026*.json"))):
        d = load_json(f, {})
        for k in ("ある", "ない", "読めない"):
            for s in d.get(k, []) or []:
                last[s] = k
    targets = [s for s, r in led.items() if r.get("状態") == "出品中" and last.get(s) == "ない"]
out = {"時刻": jst(), "対象": len(targets), "分け方": collections.Counter(), "品": []}
for s in targets:
    r = led.get(s) or {}
    url = r.get("仕入元URL") or ""
    row = {"SKU": s, "URL": url, "タイトル": (r.get("タイトル") or "")[:50]}
    ok, why = sw.rakuten_stock(url, r.get("タイトル", ""))
    if ok != "skip":
        row.update(結果={True: "ある", False: "ない", None: "読めない"}[ok], 根拠="楽天API：" + why)
        time.sleep(1.5)
    else:
        code, html = sw.fetch(url)
        ok, why = sw.judge(code, html)
        row.update(結果={True: "ある", False: "ない", None: "読めない"}[ok], 根拠=why, HTTP=code)
        if code == 200:
            av = re.findall(r'"availability"\s*:\s*"([^"]+)"', html)
            st = re.findall(r'"(?:itemStatus|status|item_status)"\s*:\s*"([A-Za-z_]+)"', html)[:5]
            text = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", html, flags=re.I)
            text = re.sub(r"<[^>]+>", " ", text)
            m = sw.SOLD_TXT.search(text)
            row.update(データの在庫=av[:3], データの状態=st, 売り切れの文字=(text[max(0, m.start() - 30):m.end() + 30].replace("\n", " ") if m else ""),
                       購入の文字=bool(sw.CART_TXT.search(text)))
        time.sleep(float(os.environ.get("STOCK_VERIFY_WAIT", "6")))   # Yahoo!フリマは速く読むと 429 で断られる
    # 根拠の分け方
    g = row.get("根拠", "")
    if row["結果"] != "ない":
        kind = "今は「%s」" % row["結果"]
    elif g.startswith("楽天API"):
        kind = "ない：楽天API"
    elif "なくなった" in g:
        kind = "ない：ページが無い（404）"
    elif "ページのデータ" in g:
        kind = "ない：ページのデータ（売り切れ）"
    elif row.get("購入の文字"):
        kind = "疑わしい：売り切れの文字と購入の文字の両方"
    else:
        kind = "ない：ページの文字だけ（購入の文字なし）"
    row["分け方"] = kind
    out["分け方"][kind] += 1
    out["品"].append(row)
out["分け方"] = dict(out["分け方"])
save_json(os.path.join(ROOT, "data", "判定", "在庫なしの確かめ.json"), out)
print(json.dumps(out["分け方"], ensure_ascii=False))
