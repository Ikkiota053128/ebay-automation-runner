"""出品中の品の商品詳細・状態の説明が、仕入れ先の状態・情報と合っているかを点検する（読むだけ・何も変えない）。
12/07 22:53 オーナー「商品詳細も仕入れ先の状態、情報を正確に記載しているかも確認して！」
- 仕入れ先の説明：メルカリ・ラクマは地引網・見回りが残した説明文（data/判定/仕入れ先の説明_*.json）、ほかは cond_note.source_text（楽天API・商品ページ）。
- 比べること：①動作（仕入れ先の「動作確認済み／ジャンク・動作未確認」とタイトルの Tested Working・状態の説明）②箱（元箱あり／箱なし・本体のみ と With Original Box/Packaging）
  ③新品／中古 ④型番が仕入れ先の説明に入っているか ⑤仕入れ先に書いてある傷・汚れ・カビ/クモリ・電池などが状態の説明に書いてあるか。
- 結果：data/判定/商品詳細の点検.json"""
import collections, glob, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, read_ledger
import cond_note

# 12/07 23:26 オーナー「2と3やって」：店のページの決まり文句（どの品にも書いてある注意書き）は、その品の状態として数えない
BOILER = re.compile(r"場合が(?:あり|ござい)ます|場合もございます|ご了承|予め|あらかじめ|中古品(?:のため|につき|ですので)|中古品は|一般的な|ご理解|"
                    r"ご容赦|神経質な方|ノークレーム|返品|ご確認ください|お問い合わせ|ストア|店舗|当店|ポイント|送料|配送|お届け|ランキング|口コミ")


def clean(t):
    parts = re.split(r"[。\n！!？?]", str(t or ""))
    return "\n".join(x for x in parts if x.strip() and not BOILER.search(x))

eb = Ebay()
DESC = {}
for f in glob.glob(os.path.join(ROOT, "data", "判定", "仕入れ先の説明_*.json")):
    DESC.update(load_json(f, {}))
rows = [r for r in read_ledger() if r.get("状態") == "出品中" and r.get("offerId") and not r["SKU"].startswith("STK-")]
t_end = time.time() + 60 * float(os.environ.get("SA_MIN", 27))
key = lambda s: re.sub(r"[^0-9A-Z]", "", str(s).upper())
out = {"時刻": jst(), "出品中": len(rows), "見た": 0, "仕入れ先が読めない": 0, "合っている": 0, "ずれ": [], "数": collections.Counter()}
for r in rows:
    if time.time() > t_end:
        out["時間切れ"] = True
        break
    s, url = r["SKU"], r.get("仕入元URL", "")
    d = DESC.get(s) or {}
    src = str(d.get("説明") or "") if isinstance(d, dict) else str(d)
    if len(src) < 5:
        src = cond_note.source_text({"url": url})
    if len(src) < 5:
        out["仕入れ先が読めない"] += 1
        continue
    try:
        it = eb.inventory_item(s)
    except EbayError as e:
        out["ずれ"].append({"SKU": s, "ずれ": ["eBay を読めない " + err_text(e)[:80]]})
        continue
    out["見た"] += 1
    p = it.get("product") or {}
    title = p.get("title") or r.get("タイトル", "")
    asp = p.get("aspects") or {}
    cd = it.get("conditionDescription") or ""
    cond = it.get("condition") or ""
    src_all = src
    src = clean(src)
    n = cond_note.notes(src)
    bad = []
    # ① 動作
    lw = bool(re.search(r"Tested Working", title)) or "Reported working" in cd
    if n["func"].startswith("Not tested") and lw:
        bad.append("動作：仕入れ先はジャンク・動作未確認なのに、eBay は動作確認済み（Tested Working）")
    if n["func"].startswith("Reported working") and not lw:
        bad.append("動作：仕入れ先は動作確認済みなのに、eBay に書いていない")
    # ② 箱
    bx = (asp.get("With Original Box/Packaging") or [""])[0]
    if "Box" in n["box"].split(", ") and bx == "No":
        bad.append("箱：仕入れ先は元箱ありなのに、eBay は箱なし（No）")
    if "Body only" in n["box"] and bx == "Yes":
        bad.append("箱：仕入れ先は本体のみなのに、eBay は箱あり（Yes）")
    # ③ 新品／中古
    if cond.startswith("NEW") and re.search(r"中古|使用感|ジャンク|USED", src) and not re.search(r"未使用|新品", src):
        bad.append("状態：仕入れ先は中古なのに、eBay は新品")
    # ④ 型番
    md = (asp.get("Model") or asp.get("MPN") or [""])[0]
    if md and md.lower() != "does not apply" and len(key(md)) >= 3 and key(md) not in key(src_all) and key(md) not in key(r.get("仕入元URL", "")) and len(src_all) >= 300:
        if not re.search(r"rakuten|shopping\.yahoo", url):   # 楽天・Yahoo!ショッピングは説明が一部だけのことがある
            bad.append("型番：%s が仕入れ先の説明に見つからない" % md)
    # ⑤ 状態の言葉
    for x in n["notes"]:
        if re.search(r"Scratches|Dents|Dirt|Rust|Cracks|Fungus|Battery", x) and x.split(" (")[0].split(" -")[0] not in cd:
            bad.append("状態の説明：仕入れ先の「%s」が eBay の状態の説明に無い" % x)
    if bad:
        out["ずれ"].append({"SKU": s, "出品ID": r.get("eBayの出品ID"), "タイトル": title[:70], "ずれ": bad,
                           "仕入れ先の文（抜き出し）": src[:400], "eBayの状態の説明": cd[:300]})
        for b in bad:
            out["数"][b.split("：")[0]] += 1
    else:
        out["合っている"] += 1
    time.sleep(0.2)
out["数"] = dict(out["数"])
save_json(os.path.join(ROOT, "data", "判定", "商品詳細の点検.json"), out)
print("見た", out["見た"], "合っている", out["合っている"], "ずれ", len(out["ずれ"]), out["数"], "読めない", out["仕入れ先が読めない"])
