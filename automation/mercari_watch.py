"""メルカリの在庫の見回り（GitHub の中のブラウザ・Playwright で表示してから読む）。
11/24 08:41 オーナー「AとC」（規約は承知済み）。11/24 08:48 の試しで、在庫あり2品・在庫なし2品を正しく見分けた。
- 出品中で仕入元が jp.mercari.com/item/ の品を、最後に仕入元を確認した日時が古い順に、1回 時刻表 メルカリの見回り → 1回の上限_件（はじめ30）まで見る。
- 品と品の間は 20〜35秒 あける（人の速さ）。ロボットの確認・アクセス制限の画面が出たら、その場でやめる。
- 「売り切れました」「削除されています」「見つかりません」→ ない／「購入手続きへ」→ ある／どちらも無い → 読めない（答えを書かない）。
- 11/29 07:32 オーナー「案1と2をやって」：①見回りを3本に分けて同時に動かす（環境の SHARD="k/n"・SKU で n 組に分け、k 組だけ見る）
  ②見る間隔を売れやすさで変える：eBay のウォッチ1以上か安い品（$200 未満）は 売れやすい品の間隔_時間（2時間）、ウォッチ0の品は 静かな品の間隔_時間（6時間）、
  出品から30日を超えた品も 静かな品の間隔_時間。ウォッチ数は GetMyeBaySelling（eBay の API・6時間使い回す・data/判定/ウォッチ数.json）。
- 答えは data/答え/（日時）_仕入元を見た_（SKU）.json（在庫の監視が取り込む・オーナーの人の答えと同じ形）。結果は data/判定/メルカリの見回り.json"""
import json, os, random, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, jst, now, save_json, read_ledger, timetable, notify

tt = timetable("メルカリの見回り") or {}
SITE_RX = re.compile(r"jp\.mercari\.com/item/|item\.fril\.jp/")   # 11/24 09:01 オーナー「楽天ラクマ…仕入れ先入れて」：ラクマ（GitHub から読める）も同じブラウザで見る
if tt.get("実行") is False:
    print("止めている")
    sys.exit(0)
n_max = int(tt.get("1回の上限_件", 40))
gap = tt.get("品の間_秒", [15, 25])
led = read_ledger()
# 11/24 08:54 オーナー「1〜3やって」：③ 見る順番を賢く。売れた品（売れたらすぐ見る）→ 見てから時間がたった品。
# 安い品（売れやすい）は 安い品の間隔_時間 ごと、ほかは ふつうの間隔_時間、出品から30日を超えた品は 古い品の間隔_時間 ごと
from common import load_json, num
import datetime as _dt
qp = os.path.join(ROOT, "data", "判定", "売れたらすぐ見る.json")
sold_q = load_json(qp, {"待ち": []}).get("待ち", [])
sold_rows = [r for r in led if r["SKU"] in sold_q and SITE_RX.search(r.get("仕入元URL") or "")]
def watch_counts():
    """出品中の品のウォッチ数（eBay の GetMyeBaySelling）。6時間使い回す"""
    wp = os.path.join(ROOT, "data", "判定", "ウォッチ数.json")
    w = load_json(wp, {})
    if w.get("t", 0) > time.time() - 6 * 3600:
        return w.get("数", {})
    res = {}
    try:
        from common import Ebay
        eb = Ebay()
        for page in range(1, 11):
            x = eb.trading("GetMyeBaySelling", "<ActiveList><Include>true</Include><Pagination><EntriesPerPage>200</EntriesPerPage><PageNumber>%d</PageNumber></Pagination></ActiveList>" % page)
            al = x.split("<ActiveList>", 1)[-1].split("</ActiveList>", 1)[0]
            items = re.findall(r"<Item>(.*?)</Item>", al, re.S)
            for it in items:
                iid = re.search(r"<ItemID>(\d+)</ItemID>", it)
                wc = re.search(r"<WatchCount>(\d+)</WatchCount>", it)
                if iid:
                    res[iid.group(1)] = int(wc.group(1)) if wc else 0
            tp = re.search(r"<TotalNumberOfPages>(\d+)</TotalNumberOfPages>", al)
            if not tp or page >= int(tp.group(1)):
                break
    except Exception as e:
        print("ウォッチ数が読めない（今までの間隔で見る）", str(e)[:150])
        return w.get("数", {})
    save_json(wp, {"t": time.time(), "時刻": jst(), "数": res})
    return res


WC = watch_counts() if tt.get("ウォッチ数で間隔を変える", True) else {}


# 12/13 17:31 オーナー「うれそう５０せんをできるだけ巡回して！」：売れそう50選の品は毎回・いちばん先に見る
HOT = {x.get("SKU") for x in (load_json(os.path.join(ROOT, "data", "判定", "売れそう.json"), {}) or {}).get("上位", [])} if tt.get("売れそう50選を毎回", True) else set()


def due(r):
    if r["SKU"] in HOT:
        return 1e8
    last = r.get("最後に仕入元を確認した日時") or ""
    try:
        t = _dt.datetime.strptime(last[:16], "%Y-%m-%d %H:%M")
    except Exception:
        try:
            t = _dt.datetime.strptime(last[:16], "%Y/%m/%d %H:%M")
        except Exception:
            return 1e9
    age_h = (_dt.datetime.utcnow() + _dt.timedelta(hours=9) - t).total_seconds() / 3600
    hot = WC.get(str(r.get("eBayの出品ID")), 0) >= 1 or (num(r.get("売値(ドル)")) or 0) < float(tt.get("安い品の線_ドル", 200))
    iv = float(tt.get("売れやすい品の間隔_時間", 2)) if hot else float(tt.get("静かな品の間隔_時間", 6))
    if not WC and not hot:
        iv = float(tt.get("ふつうの間隔_時間", 2))   # ウォッチ数が読めないときは今までどおり
    try:
        if not WC.get(str(r.get("eBayの出品ID")), 0) and (_dt.date.today() - _dt.date.fromisoformat((r.get("出品日") or "")[:10].replace("/", "-"))).days > 30:
            iv = float(tt.get("古い品の間隔_時間", tt.get("静かな品の間隔_時間", 6)))   # 12/13 15:58：売れにくい品（30日超・ウォッチ0）は 180分ごと
    except Exception:
        pass
    return age_h / iv   # 1 以上なら見る時期
import hashlib
SH = os.environ.get("SHARD", "0/1").split("/")
SH_K, SH_N = int(SH[0]), max(1, int(SH[1]))
mine = lambda sku: int(hashlib.md5(sku.encode()).hexdigest(), 16) % SH_N == SH_K
sold_rows = [r for r in sold_rows if mine(r["SKU"])]
live = [r for r in led if r.get("状態") == "出品中" and SITE_RX.search(r.get("仕入元URL") or "") and mine(r["SKU"])]
live = sorted([r for r in live if due(r) >= 1], key=lambda r: -due(r))
rows = (sold_rows + live)[:n_max]
out = {"時刻": jst(), "ある": [], "ない": [], "読めない": [], "止めた": ""}
desc_p = os.path.join(ROOT, "data", "判定", "仕入れ先の説明_%d.json" % SH_K)
descs = load_json(desc_p, {})
if rows:
    from playwright.sync_api import sync_playwright
    ans_dir = os.path.join(ROOT, "data", "答え")
    os.makedirs(ans_dir, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(locale="ja-JP", user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
        for i, r in enumerate(rows):
            if i:
                time.sleep(random.uniform(float(gap[0]), float(gap[1])))
            url = r["仕入元URL"].split("?")[0]
            try:
                pg.goto(url, wait_until="domcontentloaded", timeout=45000)
                pg.wait_for_timeout(8000)
                txt = pg.inner_text("body")[:30000]
                if "別の地域の商品を閲覧しています" in txt and "購入手続きへ" not in txt and not re.search(r"売り切れました|削除されています", txt):
                    # 米国から見ると「国/地域を選択」の画面が重なることがある → 日本を選んで続ける（11/29 07:40）
                    try:
                        pg.get_by_text("日本", exact=True).first.click(timeout=5000)
                        pg.get_by_text("続ける", exact=True).first.click(timeout=5000)
                        pg.wait_for_timeout(6000)
                        txt = pg.inner_text("body")[:30000]
                    except Exception:
                        pass
                    # 12/05：それでも画面が重なったままの品（GMC-001174 が 12/01 から読めない）は、日本を選んだあとページを開き直す
                    if "別の地域の商品を閲覧しています" in txt and "購入手続きへ" not in txt:
                        try:
                            pg.goto(url, wait_until="domcontentloaded", timeout=45000)
                            pg.wait_for_timeout(9000)
                            for lab in ("日本", "続ける"):
                                try:
                                    pg.get_by_text(lab, exact=True).first.click(timeout=4000)
                                    pg.wait_for_timeout(2500)
                                except Exception:
                                    pass
                            pg.wait_for_timeout(5000)
                            txt = pg.inner_text("body")[:30000]
                        except Exception:
                            pass
            except Exception as e:
                if not r.get("_再"):   # 12/05 09:51 オーナー「読めるまで何度もやって！」：読めない品は、この回の最後にもう一度見る
                    r["_再"] = True; rows.append(r)
                else:
                    out["読めない"].append({"SKU": r["SKU"], "理由": str(e)[:150]})
                continue
            if re.search(r"ロボットではありません|captcha|アクセスが集中|アクセスを制限|しばらくしてから", txt, re.I):
                out["止めた"] = "ロボットの確認・アクセス制限の画面（%s）" % r["SKU"]
                break
            _av = []
            if "fril.jp" in url:   # 12/01：ページの「おすすめ」のほかの品の SOLDOUT を拾わないよう、まずこの品のデータ（ld+json の在庫）を見る
                try:
                    _av = re.findall(r'"availability"\s*:\s*"([^"]+)"', pg.content())
                except Exception:
                    _av = []
            if "fril.jp" in url and _av and not re.search(r"ページは見つかりませんでした|削除されました", txt):
                if "購入申請" in txt:
                    res = "ない"
                elif any(re.search(r"InStock", a, re.I) for a in _av):
                    res = "ある"
                elif all(re.search(r"OutOfStock|SoldOut", a, re.I) for a in _av):
                    res = "ない"
                else:
                    if not r.get("_再"):   # 12/05 09:51 オーナー「読めるまで何度もやって！」：読めない品は、この回の最後にもう一度見る
                        r["_再"] = True; rows.append(r)
                    else:
                        out["読めない"].append({"SKU": r["SKU"], "理由": "ラクマ：データの在庫が分からない %s" % _av[:2]})
                    continue
            elif "fril.jp" in url:   # ラクマ：売り切れは「SOLD OUT」、販売中は「購入に進む」（11/24 09:04 の試し）
                if re.search(r"SOLD ?OUT", txt[:4000]) or re.search(r"削除されました|ページが見つかりません|ページは見つかりませんでした|存在しません", txt):
                    res = "ない"
                elif "購入申請" in txt:   # 11/24 09:54：出品者の承認が要る品に変わった → すぐ買えないので在庫0にする
                    res = "ない"
                elif "購入に進む" in txt:
                    res = "ある"
                else:
                    if not r.get("_再"):   # 12/05 09:51 オーナー「読めるまで何度もやって！」：読めない品は、この回の最後にもう一度見る
                        r["_再"] = True; rows.append(r)
                    else:
                        out["読めない"].append({"SKU": r["SKU"], "理由": "ラクマ：印が無い：" + txt[:120].replace("\n", " ")})
                    continue
            elif re.search(r"売り切れました|削除されています|ページが見つかりません|見つかりませんでした", txt):
                res = "ない"
            elif "購入手続きへ" in txt:
                res = "ある"
            else:
                if not r.get("_再"):   # 12/05 09:51 オーナー「読めるまで何度もやって！」：読めない品は、この回の最後にもう一度見る
                    r["_再"] = True; rows.append(r)
                else:
                    out["読めない"].append({"SKU": r["SKU"], "理由": "印が無い：" + txt[:80].replace("\n", " ")})
                continue
            out[res].append(r["SKU"])
            if res == "ある" and r["SKU"] not in descs:   # 11/30 07:43 オーナー「全てやって！」：付属品を送料に入れるため、説明文を残す（1品1回）
                try:
                    from page_desc import item_desc
                    d_ = item_desc(pg, txt, pg.content())
                    if d_:
                        descs[r["SKU"]] = {"説明": d_[:6000], "時刻": jst()}
                except Exception:
                    pass
            if r["SKU"] in sold_q:
                out.setdefault("売れた品", []).append({"SKU": r["SKU"], "結果": res})
            stamp = now().strftime("%Y%m%d_%H%M%S")
            with open(os.path.join(ans_dir, "%s_仕入元を見た_%s.json" % (stamp, r["SKU"])), "w", encoding="utf-8") as f:
                json.dump({"種類": "仕入元を見た", "SKU": r["SKU"], "結果": res, "見た日時": jst(), "見方": "GitHubのブラウザ"}, f, ensure_ascii=False)
        b.close()
out["組"] = "%d/%d" % (SH_K, SH_N)
save_json(desc_p, descs)
save_json(os.path.join(ROOT, "data", "判定", "メルカリの見回り%s.json" % ("" if SH_N == 1 else "_%d" % SH_K)), out)
done_sold = {x["SKU"] for x in out.get("売れた品", [])}
if done_sold:
    from common import save_json as _sj
    q = load_json(qp, {"待ち": []})
    q["待ち"] = [s for s in q.get("待ち", []) if s not in done_sold]
    _sj(qp, q)
    acc = [x["SKU"] for x in out["売れた品"] if x["結果"] == "ない"]
    if acc:
        notify("【メルカリ・事故】売れたのに仕入れ先（メルカリ）が売り切れ：" + ", ".join(acc) + "\n→ ほかで仕入れるか、買い手に連絡してください")
msg = "【メルカリの見回り %d/%d】%s 見た %d品（ある %d・ない %d・読めない %d）" % (SH_K + 1, SH_N, jst(), len(rows), len(out["ある"]), len(out["ない"]), len(out["読めない"]))
if out["ない"]:
    msg += "\n在庫なし（次の在庫の監視で eBay を0に）：" + ", ".join(out["ない"])
if out["止めた"]:
    msg += "\n⛔ 止めた：" + out["止めた"]
if out["ない"] or out["止めた"]:
    notify(msg)
print(msg)
