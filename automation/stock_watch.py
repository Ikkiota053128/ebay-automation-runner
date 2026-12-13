# ③ 在庫の監視（教科書 第6章・CLAUDE.md 5章・10章・14章）
#  仕入元のページを読み、「ある／ない／読めなかった」の3つに分ける。「読めなかった」は売り切れにしない。
#  ない → eBayの在庫を0（bulkUpdatePriceQuantity）→ getInventoryItem で0を読み直してから台帳を「在庫ゼロ」に。
#  在庫ゼロの品が戻った → 最初は人に聞く（通知で一覧を出す。戻すのは data/答え/ の「在庫を戻す」の答えが来てから）。
#  売れた品の仕入元が売り切れ → 事故としてすぐ知らせる。
#  扱うのは Inventory API へ移し終えた品（台帳に offerId がある品）・仕入元の種類 A と C だけ（B は確認リスト）。
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (hand_links, hand_only, ROOT, Ebay, EbayError, err_text, num, now, jst, settings, timetable, notify, notify_once_a_day, read_ledger, save_ledger,
                    is_target, write_run, mark_started, usual_ok, usual_add, load_json, save_json)

NAME = "在庫の監視"
UA = "Mozilla/5.0 (compatible; ebay-automation stock check)"
SOLD_TXT = re.compile(r"在庫切れ|売り切れ|SOLD\s?OUT|品切れ|在庫がありません|販売を終了|販売終了|お取り扱いできません|入荷待ち|"
                      r"このオークションは終了しています|オークションは終了|出品者により削除|この商品は削除されました|ページが見つかりません", re.I)
CART_TXT = re.compile(r"カートに入れる|カートへ入れる|購入手続きへ|買い物かごに入れる|購入する|入札する|今すぐ落札")


def kind_of(url, cfg):
    m = re.match(r"https?://([^/]+)", url or "")
    return cfg.get("仕入元の種類_ドメインごと", {}).get(m.group(1) if m else "", "") if m else ""


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ja"})
    try:
        r = urllib.request.urlopen(req, timeout=30)
        return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:  # 通信の失敗は「読めなかった」
        return None, str(e)[:120]


def _rk_call(q, relay, acc, tok):
    """楽天のAPIを中継で1回呼ぶ。返事：(json か None, エラーの文)"""
    req = urllib.request.Request(relay.rstrip("/") + "/search?" + urllib.parse.urlencode(q),
                                 headers={"User-Agent": UA, "accessKey": acc, "X-Relay-Token": tok})
    for k in range(3):   # 楽天のAPIは GAS・店の地引網と同じ鍵 → 429 なら少し待ってやり直す
        try:
            return json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")), ""
        except urllib.error.HTTPError as e:
            if e.code == 429 and k < 2:
                time.sleep(6 * (k + 1))
                continue
            try:
                body = e.read().decode("utf-8", "replace")[:600]
            except Exception:
                body = ""
            return None, "楽天API HTTP %s %s" % (e.code, body)
        except Exception as e:
            return None, "楽天API %s" % str(e)[:80]
    return None, "楽天API 返事なし"


def _rk_norm(u):
    m = re.match(r"https?://item\.rakuten\.co\.jp/([^/?#]+)/([^/?#]+)", str(u or ""))
    return (m.group(1).lower(), m.group(2).lower()) if m else None


def rakuten_stock(url, title=""):
    """楽天のページは GitHub から読めない（アクセスを断られる）ので、楽天の公式APIで見る。中継（RAKUTEN_RELAY_URL）を通す（アプリが許可したIPだけ）。
    11/19 11:10 オーナー「1と2をやって」：URLの後ろの文字は楽天の商品コードと違う店が多い（「商品コードの形が正しくない」）。
    ① 商品コード（店:URLの文字）で探す → ② だめなら「店のコード＋型番」で探して、URLが同じ品を見つける（売り切れも含めて探す）。
    返事：(ある=True／ない=False／読めなかった=None, 理由)"""
    key = _rk_norm(url)
    rid, acc = os.environ.get("RAKUTEN_APP_ID", "").strip(), os.environ.get("RAKUTEN_ACCESS_KEY", "").strip()
    relay, tok = os.environ.get("RAKUTEN_RELAY_URL", "").strip(), os.environ.get("RAKUTEN_RELAY_TOKEN", "").strip()
    if not key or not (rid and acc and relay):
        return "skip", ""
    base = {"format": "json", "formatVersion": 2, "applicationId": rid, "availability": 0}

    def pick(j):
        for it in (j or {}).get("items") or (j or {}).get("Items") or []:
            it = it.get("Item", it)
            if _rk_norm(it.get("itemUrl")) == key:
                return it
        return None

    j, err = _rk_call(dict(base, itemCode="%s:%s" % key, hits=1), relay, acc, tok)
    it = pick(j) or (((j or {}).get("items") or (j or {}).get("Items") or [None])[0] if j else None)
    if it:
        it = it.get("Item", it)
    tried = ["商品コード：" + (err[:60] if err else "見つからない")]
    if not it:   # ② 店のコード＋型番（型番が読めなければ店のコードだけ・新しい順に1ページ）
        try:
            from price_adjust import model_of
            md = model_of(title) or ""
        except Exception:
            md = ""
        plans = [dict(base, shopCode=key[0], keyword=md, hits=30)] if md and len(md) >= 3 else []
        plans += [dict(base, shopCode=key[0], hits=30, sort="-updateTimestamp", page=1)]   # 時間の上限（30分）に収まるように、店の新着は1ページだけ
        for q in plans:
            time.sleep(1.1)
            j, err = _rk_call(q, relay, acc, tok)
            if err:
                tried.append(("店＋型番：" if "keyword" in q else "店の新着：") + err[:60])
                if "HTTP 4" in err and "429" not in err and "keyword" not in q:
                    break
                continue
            it = pick(j)
            if it:
                break
        if not it:
            tried.append("店＋型番・店の新着でも見つからない")
    if not it:
        # 12/05 09:51 オーナー「仕入先が読めないから在庫ゼロにするのはやめて！」：APIがエラーを返した回は「見つからない」と数えない（読めないだけ）
        if any(("HTTP" in x or "エラー" in x or "error" in x.lower()) for x in tried):
            return None, "楽天APIが読めない（エラー）／" + "・".join(tried)[:120]
        return None, "楽天APIで商品が見つからない（消えた可能性）／" + "・".join(tried)[:120]
    return (True, "在庫あり（楽天API）") if int(it.get("availability") or 0) == 1 else (False, "売り切れ（楽天API）")


def rakuten_item(url, title=""):
    """楽天の公式APIで、URLと同じ商品を探して返す（見つからなければ None）。rakuten_stock と同じ探し方（① 商品コード → ② 店＋型番 → 店の新着）。
    11/22 16:39：写真の取り直しで、商品コードだけでは見つからない店が多かったので足した"""
    key = _rk_norm(url)
    rid, acc = os.environ.get("RAKUTEN_APP_ID", "").strip(), os.environ.get("RAKUTEN_ACCESS_KEY", "").strip()
    relay, tok = os.environ.get("RAKUTEN_RELAY_URL", "").strip(), os.environ.get("RAKUTEN_RELAY_TOKEN", "").strip()
    if not key or not (rid and acc and relay):
        return None
    base = {"format": "json", "formatVersion": 2, "applicationId": rid, "availability": 0}

    def pick(j):
        for it in (j or {}).get("items") or (j or {}).get("Items") or []:
            it = it.get("Item", it)
            if _rk_norm(it.get("itemUrl")) == key:
                return it
        return None

    j, err = _rk_call(dict(base, itemCode="%s:%s" % key, hits=1), relay, acc, tok)
    it = pick(j)
    if it:
        return it
    try:
        from price_adjust import model_of
        md = model_of(title) or ""
    except Exception:
        md = ""
    plans = [dict(base, shopCode=key[0], keyword=md, hits=30)] if md and len(md) >= 3 else []
    plans += [dict(base, shopCode=key[0], hits=30, sort="-updateTimestamp", page=p) for p in (1, 2, 3)]
    for q in plans:
        time.sleep(1.1)
        j, err = _rk_call(q, relay, acc, tok)
        if err:
            continue
        it = pick(j)
        if it:
            return it
    return None


def judge(code, html):
    """返事：(ある=True／ない=False／読めなかった=None, 理由)"""
    if code in (404, 410):
        return False, "商品ページがなくなった（%s）" % code
    if code != 200:
        return None, "HTTP %s" % code
    av = [a for b in re.findall(r"<script[^>]+application/ld\+json[^>]*>([\s\S]*?)</script>", html, re.I)
          for a in re.findall(r'"availability"\s*:\s*"([^"]+)"', b)]
    if any(re.search(r"InStock|LimitedAvailability|OnlineOnly", a, re.I) for a in av):
        return True, "在庫あり（ページのデータ）"
    if av and all(re.search(r"OutOfStock|SoldOut|Discontinued", a, re.I) for a in av):
        return False, "売り切れ（ページのデータ）"
    text = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", html, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    if SOLD_TXT.search(text):
        return False, "ページに売り切れの表示"
    if CART_TXT.search(text):
        return True, "ページに「カートに入れる」"
    return None, "在庫を判断できない"


def alt_sources(r):
    """11/26 22:36 オーナー「AとBやって」B：売れたのに仕入元に無い品の、代わりの仕入れ先の候補（同じ型番・在庫あり・安い順に3つ）。
    付け替えはしない（11/24 の香水の事故のため）。人が商品名を見て、同じ品なら買う"""
    try:
        from price_adjust import model_of
        from shop_sweep import rakuten, yahoo, keep
        from flea_sweep import compile_models
        md = model_of(r.get("タイトル"))
        if not md:
            return "\n  代わりの仕入れ先：型番が読めないので探せない"
        m = compile_models([{"maker": (r.get("タイトル") or "").split(" ")[0], "model": md, "cap": 10 ** 7}])[0]
        rk = {"id": os.environ.get("RAKUTEN_APP_ID", "").strip(), "access": os.environ.get("RAKUTEN_ACCESS_KEY", "").strip(),
              "relay": os.environ.get("RAKUTEN_RELAY_URL", "").strip(), "relay_token": os.environ.get("RAKUTEN_RELAY_TOKEN", "").strip()}
        ya = os.environ.get("YAHOO_CLIENT_ID", "").strip()
        found = []
        for fn, ok in ((lambda mm: rakuten(mm, rk), rk["id"] and rk["access"]), (lambda mm: yahoo(mm, ya), ya)):
            if not ok:
                continue
            _, items = fn(m)
            time.sleep(2)
            found += [it for it in items if it["url"] != r.get("仕入元URL") and not keep(it, m)]
        # 12/01 07:57 オーナー「全部やって」：型番がそのまま商品名にあり、付属品・ジャンク・別の品でなく、元の仕入値に近い品だけ（香水などを出さない）
        from model_grow import mkey
        from price_adjust import JUNK, ACC
        import judge
        cost = num(r.get("仕入値(円)")) or 0
        k = mkey(md)
        found = [it for it in found if k and k in mkey(it.get("title")) and not JUNK.search(it.get("title") or "") and not ACC.search(it.get("title") or "")
                 and not judge.is_acc_ja(it.get("title") or "", md) and (not cost or 0.4 * cost <= float(it.get("price") or 0) <= 2.0 * cost)]
        found.sort(key=lambda it: it["price"])
        if not found:
            return "\n  代わりの仕入れ先：楽天・Yahoo!ショッピングに、同じ型番・元の仕入値に近い在庫ありの品が見つからない（メルカリ・ヤフオクを手で探す）"
        return "\n  代わりの仕入れ先（同じ品か商品名を必ず確かめる・元の仕入値 %s円）：" % int(cost) + "".join(
            "\n   ・%s円 %s\n     %s" % (it["price"], it["title"][:50], it["url"]) for it in found[:3])
    except Exception as e:
        return "\n  代わりの仕入れ先を探せなかった：%s" % str(e)[:100]


def main():
    cfg, tt = settings(), timetable(NAME)
    live = bool(tt.get("実行"))
    scheduled = os.environ.get("GITHUB_EVENT_NAME") == "schedule"
    gap = float(tt.get("アクセスの間隔_秒", 3))
    t_end = time.time() + 60 * float(tt.get("時間の上限_分", 30)) - 120
    eb = Ebay()
    mark_started(NAME)
    if not eb.ready():
        notify_once_a_day("鍵なし_在庫の監視", "【在庫の監視】GitHub に eBay の鍵が無いので、何もしていません")
        write_run(NAME, False, 0, 1)
        return 0   # 鍵が入るまでは毎回赤くしない（知らせは1日1回）
    ledger = read_ledger()
    today = jst()[:10]
    # A・C は毎回。B（個人のフリマ・オークション）は1品1日1回だけ（2026-11-18 オーナー承認：プログラムが見る）
    rows = [r for r in ledger if is_target(r) and r.get("状態") in ("出品中", "在庫ゼロ", "売れた")
            and not hand_only(r.get("仕入元URL")) and (kind_of(r.get("仕入元URL"), cfg) in ("A", "C")
                 or (kind_of(r.get("仕入元URL"), cfg) == "B" and "mercari" not in str(r.get("仕入元URL"))   # メルカリは機械で見ない（オーナーの決めごと）
                     and (tt.get("フリマも毎回", False) or not str(r.get("最後に仕入元を確認した日時", "")).startswith(today))))]
    # ↑ 11/26 22:36 オーナー「AとBやって」A：Yahoo!フリマ・ヤフオクも毎回（1日6回）見る（時刻表 在庫の監視 → フリマも毎回 true）
    rows.sort(key=lambda r: r.get("最後に仕入元を確認した日時", ""))   # 長く見ていない品から（メルカリ・Amazon は人が見る）
    # 12/13 15:58 オーナー「全て取り入れて」（zaiko の指示書）：品ごとに見る間隔を分ける。
    # 1点物（Yahoo!フリマ・ヤフオク）とウォッチのある品は 危ない品の間隔_分（10分）、店の品は ふつうの間隔_分（60分）、
    # 出品から30日を超えてウォッチ0の品は 売れにくい品の間隔_分（180分）。在庫ゼロの品（戻るのを待つ）は ふつう。売れた品・読めなかった品は毎回。
    if tt.get("品ごとの間隔"):
        import datetime as _dt
        _wc = (load_json(os.path.join(ROOT, "data", "判定", "ウォッチ数.json"), {}) or {}).get("数", {})
        _unk0 = load_json(os.path.join(ROOT, "data", "在庫の監視", "読めない回数.json"), {})
        _now = _dt.datetime.utcnow() + _dt.timedelta(hours=9)
        # 12/13 17:31 オーナー「うれそう５０せんをできるだけ巡回して！」：売れそう50選の品は毎回見る（売れそう50選の間隔_分）
        _hot = {x.get("SKU") for x in (load_json(os.path.join(ROOT, "data", "判定", "売れそう.json"), {}) or {}).get("上位", [])}
        def _iv(r):
            if r["SKU"] in _hot and r.get("状態") in ("出品中", "在庫ゼロ"):
                return float(tt.get("売れそう50選の間隔_分", 0))
            w = _wc.get(str(r.get("eBayの出品ID")), 0)
            try:
                old = (_now.date() - _dt.date.fromisoformat((r.get("出品日") or "")[:10].replace("/", "-"))).days > 30
            except ValueError:
                old = False
            if r.get("状態") == "出品中" and old and not w:
                return float(tt.get("売れにくい品の間隔_分", 180))
            if r.get("状態") == "出品中" and (w or kind_of(r.get("仕入元URL"), cfg) == "B"):
                return float(tt.get("危ない品の間隔_分", 10))
            return float(tt.get("ふつうの間隔_分", 60))
        def _due(r):
            if r.get("状態") == "売れた" or _unk0.get(r["SKU"]):
                return True
            try:
                t = _dt.datetime.strptime(str(r.get("最後に仕入元を確認した日時", ""))[:16].replace("/", "-"), "%Y-%m-%d %H:%M")
            except ValueError:
                return True
            return (_now - t).total_seconds() / 60 >= _iv(r) - 2
        _n0 = len(rows)
        rows = [r for r in rows if _due(r)]
        rows = [r for r in rows if r["SKU"] in _hot] + [r for r in rows if r["SKU"] not in _hot]   # 売れそう50選を先に
        print("品ごとの間隔：見る時期の品 %d／%d（売れそう50選 %d）" % (len(rows), _n0, sum(1 for r in rows if r["SKU"] in _hot)))
    # B：売れた品（受注の通知が入れる 売れたらすぐ見る）を、いちばん先に見る
    _qp = os.path.join(ROOT, "data", "判定", "売れたらすぐ見る.json")
    _sold_q = [x for x in load_json(_qp, {"待ち": []}).get("待ち", []) if x]
    if _sold_q:
        _first = [r for r in ledger if r["SKU"] in _sold_q and not hand_only(r.get("仕入元URL"))]
        _fs = {r["SKU"] for r in _first}
        rows = _first + [r for r in rows if r["SKU"] not in _fs]
    # メルカリなど機械で見ない仕入元は、人が見た答え（data/答え/ の {"種類": "仕入元を見た", "SKU": …, "結果": "ある"|"ない"}）を使う（教科書 第18章）
    import glob, shutil
    human, hfiles = {}, []
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "答え", "*.json"))):
        a = load_json(f, {})
        if a.get("種類") == "仕入元を見た" and a.get("結果") in ("ある", "ない"):
            human[str(a.get("SKU", ""))] = a["結果"] == "ある"
            hfiles.append(f)
    have = {r["SKU"] for r in rows}
    rows = [r for r in ledger if r["SKU"] in human and r["SKU"] not in have and is_target(r) and r.get("状態") in ("出品中", "在庫ゼロ", "売れた")] + rows
    unk = load_json(os.path.join(ROOT, "data", "在庫の監視", "読めない回数.json"), {})
    nai = load_json(os.path.join(ROOT, "data", "在庫の監視", "ないの回数.json"), {})   # 12/01 09:09 オーナー「1〜4」：続けて「ない」と読んだ回数
    out = {"ある": [], "ない": [], "読めない": []}
    why_unk = {}
    zero, back, accident, gone404, alerts = [], [], [], [], []
    # 12/05 09:51 オーナー「仕入先が読めない場合は、読めるまで何度もやって！」：読めなかった品は、同じ回の中で最大2回まで読み直す（20秒あけて）
    _queue, _try_no, _retry = list(rows), 0, []
    while _queue:
      for r in _queue:
        if time.time() > t_end:
            break
        code = None
        if r["SKU"] in human:
            ok, why = human[r["SKU"]], "あなたが見た"
        else:
            ok, why = rakuten_stock(r["仕入元URL"], r.get("タイトル", ""))
        if ok == "skip":
            code, html = fetch(r["仕入元URL"])
            ok, why = judge(code, html)
        elif r["SKU"] not in human:
            time.sleep(1.5)   # 楽天APIの節度（1.5秒に1回）
        if ok is None and _try_no < 2 and "見つからない" not in why and time.time() < t_end - 60:
            _retry.append(r)   # 読めない → この回の最後にもう一度読む（数えない）
            continue
        if ok is not None:   # 12/05：読めなかった品は「確かめた」にしない（確かめられていない品として知らせる）
            r["最後に仕入元を確認した日時"] = jst()
        # 12/02 19:19 オーナー「なぜ在庫がなくなれば、あなたが判断して在庫ゼロにしない？毎回私の指示はいらない!教科書通リ」：
        # 楽天で商品が3回続けて見つからない（商品コードが無い・店＋型番・店の新着でも無い）品は、消えた＝売り切れとして在庫0にする（人に聞かない）
        if ok is None and "見つからない" in why and "rakuten" in str(r.get("仕入元URL")) and unk.get(r["SKU"], 0) + 1 >= 3:
            ok, why = False, "楽天API：%d回続けて見つからない（商品が消えた）" % (unk.get(r["SKU"], 0) + 1)
        if ok is None:
            unk[r["SKU"]] = unk.get(r["SKU"], 0) + 1
            out["読めない"].append(r["SKU"])
            why_unk[why[:60]] = why_unk.get(why[:60], 0) + 1
            if unk[r["SKU"]] == 3:
                if "見つからない" in why and "rakuten" in str(r.get("仕入元URL")):   # 11/19 11:10 オーナー「1と2をやって」：消えた疑い → 在庫0の候補として知らせる（自動では0にしない）
                    alerts.append("楽天で3回続けて見つからない（消えた疑い・在庫0の候補）%s %s" % (r["SKU"], r.get("仕入元URL")))
                else:
                    alerts.append("読めない状態が3回続いた %s（%s）" % (r["SKU"], why))
        else:
            unk.pop(r["SKU"], None)
            if ok:
                nai.pop(r["SKU"], None)
            else:
                nai[r["SKU"]] = nai.get(r["SKU"], 0) + 1
            out["ある" if ok else "ない"].append(r["SKU"])
            if code in (404, 410):
                gone404.append(r["SKU"])
            if r["状態"] == "売れた" and not ok:
                accident.append("%s（%s）\n  %s%s" % (r["SKU"], why, hand_links(r.get("タイトル")), alt_sources(r)))
            elif r["状態"] == "出品中" and not ok:
                # 12/01 08:51 オーナー「OK」：確かな根拠の売り切れ（ページが無い・ページのデータ・楽天API・オークション終了/在庫がありません）は、件数の上限で止めない
                r["_確か"] = bool(code in (404, 410) or "ページのデータ" in why or "楽天API" in why or
                                (why == "ページに売り切れの表示" and code == 200 and re.search(r"このオークションは終了|在庫がありません", html or "")) or
                                nai.get(r["SKU"], 0) >= 2)   # 12/01 09:09 オーナー「1〜4」：2回続けて「ない」も確か
                zero.append(r)
            elif r["状態"] == "在庫ゼロ" and ok:
                back.append(r["SKU"])
        if r["SKU"] not in human:
            time.sleep(gap)
      _queue, _retry = _retry, []
      _try_no += 1
      if _queue:
          time.sleep(20)
    save_json(os.path.join(ROOT, "data", "在庫の監視", "読めない回数.json"), unk)
    save_json(os.path.join(ROOT, "data", "在庫の監視", "ないの回数.json"), nai)
    if _sold_q:   # 見終わった売れた品は、売れたらすぐ見る の列から外す（メルカリ・ラクマの品は mercari_watch が外す）
        _seen = set(out["ある"]) | set(out["ない"])
        _q = load_json(_qp, {"待ち": []})
        _q["待ち"] = [x for x in _q.get("待ち", []) if x not in _seen]
        save_json(_qp, _q)
    if accident:   # 事故はすぐ知らせる（第6章）
        notify("【在庫の監視・事故】売れたのに仕入元に無い：\n" + "\n".join(accident) +
               "\n→ キャンセルは取引不良になります。下の代わりの仕入れ先（同じ型番）で買えないか先に見てください。")
    msg = ["【在庫の監視】%s %s：見た %d品（ある %d・ない %d・読めなかった %d）" %
           (jst(), "本番" if live else "ドライラン", len(out["ある"]) + len(out["ない"]) + len(out["読めない"]),
            len(out["ある"]), len(out["ない"]), len(out["読めない"]))]
    # 予備の仕入れ先（GAS の ysBackup_ と同じ考え方）：仕入元で売り切れた品は、楽天・Yahoo!ショッピングで同じ型番の在庫ありの品を探す。
    # 仕入値が前の仕入値以下（＝利益が減らない）で、商品名に型番がはっきりある品が見つかれば、仕入元を付け替えて在庫を0にしない
    switched = []
    if zero and tt.get("予備の仕入れ先", False):   # 11/24 06:48 オーナー「至急1〜4やって」：香水を SP-1 とまちがえた事故で止めた（時刻表 在庫の監視 → 予備の仕入れ先）
        try:
            from price_adjust import model_of
            from shop_sweep import rakuten, yahoo, keep
            from flea_sweep import compile_models
            rk = {"id": os.environ.get("RAKUTEN_APP_ID", "").strip(), "access": os.environ.get("RAKUTEN_ACCESS_KEY", "").strip(),
                  "relay": os.environ.get("RAKUTEN_RELAY_URL", "").strip(), "relay_token": os.environ.get("RAKUTEN_RELAY_TOKEN", "").strip()}
            ya = os.environ.get("YAHOO_CLIENT_ID", "").strip()
            keep_zero = []
            for r in zero:
                md = model_of(r.get("タイトル"))
                cost = num(r.get("仕入値(円)")) or 0
                if not md or not cost:
                    keep_zero.append(r)
                    continue
                m = compile_models([{"maker": (r.get("タイトル") or "").split(" ")[0], "model": md, "cap": int(cost)}])[0]
                best = None
                for fn, ok in ((lambda mm: rakuten(mm, rk), rk["id"] and rk["access"]), (lambda mm: yahoo(mm, ya), ya)):
                    if not ok:
                        continue
                    code, items = fn(m)
                    time.sleep(3)
                    for it in items:
                        if it["url"] != r.get("仕入元URL") and not keep(it, m) and it["price"] <= cost and (not best or it["price"] < best["price"]):
                            best = it
                if best:
                    switched.append({"SKU": r["SKU"], "仕入元URL": best["url"], "仕入値(円)": best["price"],
                                     "メモ": ((r.get("メモ") or "") + "・%s 予備の仕入れ先に付け替え（前：%s %s円）" % (jst(), r.get("仕入元URL"), int(cost)))[:500]})
                else:
                    keep_zero.append(r)
            zero = keep_zero
            if switched:
                if live:
                    save_ledger(switched, ["仕入元URL", "仕入値(円)", "メモ"], NAME)
                msg.append("予備の仕入れ先に付け替え%s %d品：%s" % ("" if live else "（案）", len(switched), ", ".join(x["SKU"] for x in switched[:10])))
        except Exception as e:
            msg.append("予備の仕入れ先を探せなかった：%s" % str(e)[:120])
    zero_all = list(zero)
    cap = int(tt.get("1回に在庫ゼロにする上限_件", 20))
    done, bad = [], []
    if zero:
        pass
    if why_unk:
        msg.append("読めなかった理由：" + "・".join("%s %d" % kv for kv in sorted(why_unk.items(), key=lambda x: -x[1])[:4]))
    if zero:
        msg.append("在庫を0にする%s %d件：%s" % ("" if live else "案", len(zero), ", ".join(r["SKU"] for r in zero[:20])))
    if live and zero:
        sure = [r for r in zero if r.get("_確か")]
        weak = [r for r in zero if not r.get("_確か")]
        ok, why = usual_ok(NAME, len(weak)) if weak else (True, "")
        if weak and (len(weak) > cap or not ok):
            msg.append("止めました（文字だけで売り切れ %d件・上限 %d件 / %s）。多すぎるので人が確かめてください：%s" % (
                len(weak), cap, why, ", ".join(r["SKU"] for r in weak[:20])))
            weak = []
        if sure:
            msg.append("確かな根拠で売り切れ %d件は、上限で止めずに0にします" % len(sure))
        zero = sure + weak
        res = eb.bulk_update([{"sku": r["SKU"], "shipToLocationAvailability": {"quantity": 0}} for r in zero]) if zero else {}
        for r in zero:
            okp, body = res.get(r["SKU"], (False, {}))
            if okp:
                try:
                    q = eb.inventory_item(r["SKU"]).get("availability", {}).get("shipToLocationAvailability", {}).get("quantity")
                    okp = q == 0
                    body = {"errors": [{"message": "読み直した在庫が %s" % q}]} if not okp else body
                except EbayError as e:
                    okp, body = False, {"errors": [{"message": err_text(e)}]}
            if okp:
                r["状態"] = "在庫ゼロ"
                done.append(r)
            else:
                bad.append((r["SKU"], err_text(body)))
        msg.append("在庫を0にした %d件・失敗 %d件" % (len(done), len(bad)))
        for s, e in bad[:5]:
            msg.append("失敗 %s：%s" % (s, e))
    if back:
        msg.append("仕入元に在庫が戻った（出品に戻すか聞きます。戻すなら「SKU○○を出品に戻して」と伝えてください）：" + ", ".join(back[:30]))
    if gone404:
        msg.append("仕入元のページが無くなった（404）：" + ", ".join(gone404[:20]))
    msg += alerts
    usual_add(NAME, len([x for x in out["ない"] if x not in human]), scheduled)   # 人の答えは「ふだん」に数えない（10章 6）
    if hfiles:
        os.makedirs(os.path.join(ROOT, "data", "答え", "取り込み済み"), exist_ok=True)
        for f in hfiles:
            shutil.move(f, os.path.join(ROOT, "data", "答え", "取り込み済み", os.path.basename(f)))
        msg.append("あなたが見た仕入元の答えを取り込んだ：%d件" % len(hfiles))
    # 台帳：確認日時（全部）と状態（0にできた品だけ）
    save_ledger(rows, ["最後に仕入元を確認した日時"], NAME)
    _badset = {sku for sku, _ in bad}
    _bad_rows = [r for r in zero if r["SKU"] in _badset]   # 12/02 19:21：在庫0を eBay に断られた1点物も、終える（在庫0にできないまま出品中に残さない）
    if done or _bad_rows:
        if done:
            save_ledger(done, ["状態"], NAME)
        # 11/26 22:39 オーナー「教科書通りやって」：個人の1点物（メルカリ・Yahoo!フリマ・ラクマ・ヤフオク）は在庫ゼロになったら終える（教科書 5章）
        one = [r for r in done + _bad_rows if re.search(r"mercari|paypayfleamarket|auctions\.yahoo|fril\.jp", str(r.get("仕入元URL")))]
        # 12/01 09:09 オーナー「1〜4」：1点物は、その場で終える（withdraw → 読み直して UNPUBLISHED → 台帳を「終了」）。できなかった品だけ取り下げの一覧へ
        ended = []
        for r in (one if live else []):
            if not r.get("offerId"):
                continue
            try:
                eb.withdraw(r["offerId"])
                o = [x for x in eb.offers_of(r["SKU"]) if x.get("offerId") == r["offerId"]]
                if o and o[0].get("status") == "UNPUBLISHED":
                    ended.append({"SKU": r["SKU"], "状態": "終了", "メモ": ((r.get("メモ") or "") + "・%s 1点物が仕入れ先で売り切れ → 終えた（在庫の監視）" % jst())[:500]})
            except EbayError:
                pass
        if ended:
            save_ledger(ended, ["状態", "メモ"], NAME)
            msg.append("1点物をその場で終えた %d品：%s" % (len(ended), ", ".join(x["SKU"] for x in ended[:10])))
        _ended = {x["SKU"] for x in ended}
        one = [r for r in one if r["SKU"] not in _ended]
        if one and live:
            wp = os.path.join(ROOT, "data", "判定", "取り下げ.json")
            w = load_json(wp, {"待ち": [], "済み": []})
            w["待ち"] = list(dict.fromkeys(w.get("待ち", []) + [r["SKU"] for r in one if r.get("offerId")]))
            save_json(wp, w)
            ep = os.path.join(ROOT, "data", "判定", "終える_旧出品.json")
            e = load_json(ep, {"本番": False, "SKU": []})
            old_ = [r["SKU"] for r in one if not r.get("offerId")]
            if old_:
                e["SKU"] = list(dict.fromkeys((e.get("SKU") or []) + old_))
                e["本番"] = True
                save_json(ep, e)
            msg.append("個人の1点物で在庫ゼロ → 終える一覧へ %d品：%s" % (len(one), ", ".join(r["SKU"] for r in one[:10])))
    # 12/01 09:09 オーナー「1〜4」：仕入れ先で売り切れなのに出品中のまま残った品（止まった・失敗した）を残し、目立つ知らせを送る
    _done = {r["SKU"] for r in done}
    stuck = [r["SKU"] for r in zero_all if r["SKU"] not in _done]
    stuck = sorted(set(stuck) | {s for s, _ in bad})
    save_json(os.path.join(ROOT, "data", "在庫の監視", "売り切れなのに出品中.json"), {"時刻": jst(), "SKU": stuck})
    if stuck and live:
        notify("🚨【在庫の監視・要対応】仕入れ先で売り切れなのに出品中 %d品（このまま売れるとキャンセル＝取引不良）：%s\n→ Claude に「売り切れなのに出品中を直して」と伝えてください" % (
            len(stuck), ", ".join(stuck[:30])))
    save_json(os.path.join(ROOT, "data", "在庫の監視", now().strftime("%Y%m%d_%H%M") + ".json"),
              {"時刻": jst(), "本番": live, "ある": out["ある"], "ない": out["ない"], "読めない": out["読めない"],
               "在庫を0にした": [r["SKU"] for r in done], "失敗": bad, "戻った": back, "事故": accident, "読めない理由": why_unk})
    # 12/05 09:51 オーナー「今後は私の指示なしで自動で終了して！」：offerId の無い出品中の品（古い出品・自動化で在庫を見られない品）は、
    # Trading API の EndFixedPriceItem で終える（GetItem で終了を確かめてから台帳を終了）
    if live:
        try:
            _ends = [r2 for r2 in read_ledger() if r2.get("状態") == "出品中" and not r2.get("offerId") and r2.get("eBayの出品ID")
                     and not str(r2.get("SKU", "")).startswith("STK-")]
            _ended, _endbad = [], []
            for r2 in _ends[:30]:
                try:
                    eb.trading("EndFixedPriceItem", "<ItemID>%s</ItemID><EndingReason>NotAvailable</EndingReason>" % r2["eBayの出品ID"])
                    _g = eb.trading("GetItem", "<ItemID>%s</ItemID>" % r2["eBayの出品ID"])
                    if re.search(r"<ListingStatus>(Completed|Ended)</ListingStatus>", _g):
                        r2["状態"] = "終了"
                        r2["メモ"] = (r2.get("メモ") or "") + "・%s 在庫を見られない古い出品なので終えた（24章）" % jst()
                        _ended.append(r2)
                    else:
                        _endbad.append(r2["SKU"])
                except EbayError as e:
                    _endbad.append("%s（%s）" % (r2["SKU"], err_text(e)[:120]))
            if _ended:
                save_ledger(_ended, ["状態", "メモ"], "在庫を見られない古い出品を終えた")
            if _ended or _endbad:
                notify("【在庫の監視】在庫を見られない古い出品（offerId なし）を終えた %d品：%s%s" % (
                    len(_ended), ", ".join(r2["SKU"] for r2 in _ended[:20]), ("\n終えられない：" + ", ".join(_endbad[:10])) if _endbad else ""))
        except Exception as e:
            print("古い出品を終えられなかった", str(e)[:150])
    # 12/05 09:44 オーナー（24章）：12時間以上仕入れ先を確かめられていない出品中の品を、新しく増えた品だけ知らせる
    try:
        import datetime as _d2
        _n2 = _d2.datetime.now(_d2.timezone(_d2.timedelta(hours=9))).replace(tzinfo=None)
        _old = []
        for r2 in read_ledger():
            if r2.get("状態") != "出品中" or str(r2.get("SKU", "")).startswith("STK-"):
                continue
            try:
                _t2 = _d2.datetime.strptime((r2.get("最後に仕入元を確認した日時") or "")[:16].replace("/", "-"), "%Y-%m-%d %H:%M")
            except Exception:
                _t2 = None
            if not _t2 or (_n2 - _t2).total_seconds() > 12 * 3600:
                _old.append(r2["SKU"])
        _np = os.path.join(ROOT, "data", "在庫の監視", "確かめられていない.json")
        _prev = set((load_json(_np, {}) or {}).get("知らせた", []))
        _new = [x for x in _old if x not in _prev]
        save_json(_np, {"時刻": jst(), "SKU": _old, "知らせた": sorted(_prev & set(_old) | set(_new))})
        if _new and live:
            notify("⚠️【在庫の監視】12時間以上、仕入れ先を確かめられていない出品中の品 %d品（新しく %d品）：%s\n→ 売れると在庫切れのキャンセルのおそれ。手で確かめるか、Claude に伝えてください" % (
                len(_old), len(_new), ", ".join(_new[:30])))
    except Exception as e:
        print("確かめられていない品を数えられなかった", str(e)[:150])
    # 11/26 22:44 オーナー「在庫確認は、仕入れ先ごとしっかり毎日確認して！」：仕入れ先ごとに、最後に在庫を見てからの時間を毎回知らせる
    try:
        import collections, datetime as _d
        _now = _d.datetime.now(_d.timezone(_d.timedelta(hours=9))).replace(tzinfo=None)
        _names = [("mercari", "メルカリ"), ("paypayfleamarket", "Yahoo!フリマ"), ("auctions.yahoo", "ヤフオク"), ("fril", "ラクマ"),
                  ("rakuten", "楽天"), ("shopping.yahoo", "Yahoo!ショッピング"), ("amazon", "Amazon")]
        fr = collections.defaultdict(lambda: [0, 0, 0.0])
        for r2 in read_ledger():
            if r2.get("状態") != "出品中" or str(r2.get("SKU", "")).startswith("STK-"):
                continue
            nm = next((n for k, n in _names if k in str(r2.get("仕入元URL"))), "店ほか")
            t = str(r2.get("最後に仕入元を確認した日時", ""))[:16]
            try:
                h = (_now - _d.datetime.strptime(t, "%Y-%m-%d %H:%M")).total_seconds() / 3600
            except ValueError:
                h = 999
            b = fr[nm]
            b[0] += 1
            b[2] = max(b[2], h)
            if h > 8:
                b[1] += 1
        line = "・".join("%s %d品（8時間より前 %d・いちばん古い %s）" % (k, v[0], v[1], "未確認" if v[2] >= 999 else "%d時間" % v[2])
                        for k, v in sorted(fr.items(), key=lambda x: -x[1][0]))
        msg.append("仕入れ先ごとの見回り：" + line)
        save_json(os.path.join(ROOT, "data", "在庫の監視", "仕入れ先ごと.json"), {"時刻": jst(), "仕入れ先": {k: {"出品中": v[0], "8時間より前": v[1], "いちばん古い_時間": round(v[2])} for k, v in fr.items()}})
    except Exception as e:
        msg.append("仕入れ先ごとの見回りを数えられなかった：%s" % str(e)[:100])
    write_run(NAME, not bad, len(rows), len(bad) + len(alerts))
    notify("\n".join(msg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
