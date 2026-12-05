"""offerId の無い古い出品（GAS・Trading API で出した品）を Trading API の EndFixedPriceItem で終える（手で動かす）。
12/05 09:46 オーナー「なぜここ読めない？」：offerId が無い品は自動化（在庫の監視・取り下げ）が扱えず、12/01 に終えると決めた7品が出品中のまま残っていた。
- 対象：END_SKU（カンマ区切り）。台帳で「出品中」・offerId が無い・eBayの出品ID がある品だけ。
- 終えたあと GetItem で ListingStatus が Completed/Ended になったのを確かめてから、台帳を「終了」にする（5章）。"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import Ebay, EbayError, err_text, jst, read_ledger, save_ledger, notify

skus = [s for s in os.environ.get("END_SKU", "").split(",") if s]
rows = [r for r in read_ledger() if r["SKU"] in skus and r.get("状態") == "出品中" and not r.get("offerId") and r.get("eBayの出品ID")]
eb = Ebay()
done, bad = [], []
for r in rows:
    iid = r["eBayの出品ID"]
    try:
        x = eb.trading("EndFixedPriceItem", "<ItemID>%s</ItemID><EndingReason>NotAvailable</EndingReason>" % iid)
        ack = (re.search(r"<Ack>([^<]*)</Ack>", x) or [None, ""])[1]
        msg = (re.search(r"<LongMessage>([^<]*)</LongMessage>", x) or [None, ""])[1]
        g = eb.trading("GetItem", "<ItemID>%s</ItemID>" % iid)
        st = (re.search(r"<ListingStatus>([^<]*)</ListingStatus>", g) or [None, ""])[1]
        if st in ("Completed", "Ended"):
            r["状態"] = "終了"
            r["メモ"] = (r.get("メモ") or "") + "・%s 古い出品を EndFixedPriceItem で終えた（12/05 09:46）" % jst()
            done.append(r)
        else:
            bad.append((r["SKU"], "Ack %s・ListingStatus %s・%s" % (ack, st, msg[:300])))
    except EbayError as e:
        bad.append((r["SKU"], err_text(e)[:300]))
if done:
    save_ledger(done, ["状態", "メモ"], "古い出品を終えた")
out = "【古い出品を終える】%s 対象 %d品・終えた %d品・失敗 %d品" % (jst(), len(rows), len(done), len(bad))
out += "".join("\n失敗 %s：%s" % b for b in bad[:10])
print(out)
notify(out)
sys.exit(1 if bad else 0)
