"""管理画面（12/13 15:58 オーナー「管理画面も作って！」）。30分おきに、データ置き場の台帳と記録から画面のデータを作り、
パスワード（GitHub の Secret DASH_PASS）で暗号にして、公開リポジトリの GitHub Pages に置く（暗号なので、パスワードを知らない人には読めない）。
暗号：PBKDF2-SHA256（20万回）で鍵を作り AES-256-GCM。ブラウザの WebCrypto で戻す。
- 4章：買い手の情報（名前・住所・注文番号・メッセージ）は入れない。台帳の SKU・品名・値段・仕入値・仕入れ先・見回りの時刻と、記録の数字だけ。
- 見るだけの画面（eBay を変えるボタンは付けない）。手で出品したい品は、画面の「出品を送る」から GitHub の Issue へ。"""
import base64, csv, datetime as dt, glob, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, jst, load_json, num, read_ledger, settings, timetable, floor_price, profit_yen, hand_only

OUT = os.environ.get("DASH_OUT", "_site")


def src_of(u):
    u = u or ""
    for k, n in (("mercari", "メルカリ"), ("fril.jp", "ラクマ"), ("paypayfleamarket", "Yahoo!フリマ"), ("auctions.yahoo", "ヤフオク"),
                 ("rakuten", "楽天"), ("shopping.yahoo", "Yahoo!ショッピング"), ("netmall.hardoff", "オフモール"), ("amazon", "Amazon")):
        if k in u:
            return n
    return "その他" if u else "（無し）"


def age_min(t):
    m = re.search(r"(\d{4})[-/](\d+)[-/](\d+)[ T](\d+):(\d+)", t or "")
    if not m:
        return None
    return round(((dt.datetime.utcnow() + dt.timedelta(hours=9)) - dt.datetime(*map(int, m.groups()))).total_seconds() / 60)


def materials(act):
    """出品の編集の材料（12/13 16:20）：出品中の品の今のタイトル・項目・写真・カテゴリ、カテゴリの項目一覧、仕入れ先の商品名・説明。
    eBay から読むのは3時間に1回（data/判定/編集の材料.json に写し）・カテゴリの項目一覧は7日使い回す。"""
    import time
    from common import Ebay, EbayError
    mp = os.path.join(ROOT, "data", "判定", "編集の材料.json")
    m = load_json(mp, {}) or {}
    if m.get("t", 0) > time.time() - 3 * 3600 and set(i["sku"] for i in act) <= set(m.get("品", {})):
        return m
    eb = Ebay()
    if not eb.ready():
        return m
    items, cats = {}, m.get("カテゴリ", {}) if m.get("ct", 0) > time.time() - 7 * 86400 else {}
    skus = [i["sku"] for i in act]
    for k in range(0, len(skus), 25):
        try:
            _, res = eb.call("POST", "/sell/inventory/v1/bulk_get_inventory_item", {"requests": [{"sku": x} for x in skus[k:k + 25]]})
        except EbayError:
            continue
        for x in (res or {}).get("responses") or []:
            p = (x.get("inventoryItem") or {}).get("product") or {}
            items[x.get("sku")] = {"title": p.get("title", ""), "asp": p.get("aspects") or {}, "img": (p.get("imageUrls") or [])[:12]}
    led = {r["SKU"]: r for r in read_ledger()}
    for sku in skus:
        if sku not in items:
            continue
        try:
            offs = [o for o in eb.offers_of(sku) if o.get("offerId") == led.get(sku, {}).get("offerId")]
            items[sku]["cat"] = offs[0].get("categoryId") if offs else ""
        except EbayError:
            items[sku]["cat"] = (m.get("品", {}).get(sku) or {}).get("cat", "")
    for cid in {v.get("cat") for v in items.values() if v.get("cat")} - set(cats):
        try:
            _, a = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_item_aspects_for_category?category_id=" + cid)
            cats[cid] = [{"n": x["localizedAspectName"], "req": bool((x.get("aspectConstraint") or {}).get("aspectRequired")),
                          "free": (x.get("aspectConstraint") or {}).get("aspectMode") != "SELECTION_ONLY",
                          "v": [y.get("localizedValue") for y in (x.get("aspectValues") or [])[:60]]} for x in (a or {}).get("aspects") or []]
        except EbayError:
            pass
    # 12/13 16:40 オーナー「ちゃっとGPTも同じ構造で」：ChatGPT の文に「カテゴリ: 名前」を入れるため、カテゴリの名前も読む（変わらないので使い回す）
    cnames = dict(m.get("カテゴリ名") or {})
    for cid in [c for c in cats if c not in cnames]:
        try:
            _, a = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_category_subtree?category_id=" + cid)
            cnames[cid] = (((a or {}).get("categorySubtreeNode") or {}).get("category") or {}).get("categoryName", "")
        except EbayError:
            pass
    desc = {}
    for f in glob.glob(os.path.join(ROOT, "data", "判定", "仕入れ先の説明_*.json")):
        for k, v in (load_json(f, {}) or {}).items():
            if isinstance(v, dict) and v.get("説明"):
                desc[k] = v["説明"]
    jp = (m.get("jp") or {})
    want = {sku: led.get(sku, {}).get("仕入元URL") for sku in skus if sku not in jp}
    urls = {u: s for s, u in want.items() if u}
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "判定", "記録", "*.json")))[::-1][:400]:
        if not urls:
            break
        d = load_json(f, [])
        for x in (d if isinstance(d, list) else d.get("結果", [])):
            u = x.get("url")
            if u in urls and x.get("仕入元の商品名"):
                jp[urls.pop(u)] = x["仕入元の商品名"]
    for sku, v in items.items():
        v["jp"] = jp.get(sku, "")
        v["desc"] = re.sub(r"\s+", " ", desc.get(sku, ""))[:700]
    m = {"t": time.time(), "ct": m.get("ct") if m.get("カテゴリ") and cats == m.get("カテゴリ") else time.time(), "時刻": jst(), "品": items, "カテゴリ": cats, "カテゴリ名": cnames, "jp": jp}
    from common import save_json
    save_json(mp, m)
    return m


def du_yen(p, r, cfg):
    """関税の見積（円）＝売値×為替×関税率（台帳の出品したときの関税率）"""
    try:
        from common import cur_fx, pct
        d = pct(r.get("関税率"))
        return round(p * cur_fx(cfg, r) * d) if p and d is not None else None
    except Exception:
        return None


def pr_rate(p, py, r, cfg):
    """利益率（%）＝見込み利益 ÷（売値×為替）。12/15 10:13 オーナー「利益率も書いて」"""
    try:
        from common import cur_fx
        return round(py / (p * cur_fx(cfg, r)) * 100, 1) if p and py is not None else None
    except Exception:
        return None


def sell_cands():
    """12/19 12:30 オーナー「過去に渡した言葉…利益が出る、売れそうな商品は出品候補に上げて」→「管理画面の候補に並べるだけ」：
    アニメグッズ・ゲーム・おもちゃと本の判定（ドライラン）で GO の品のうち、売れた言葉で見つけて（28章）商品名が売れた言葉に合う品だけ。"""
    out = []
    try:
        import sold_match as sm
    except Exception:
        sm = None
    acted = set((load_json(os.path.join(ROOT, "data", "手動", "押した.json"), {}) or {}).keys())   # 12/19 20:54 出品する・出品しないを押した品は出さない
    for k in ["フィギュア", "アニメグッズ", "ゲーム", "おもちゃと本"]:   # 12/19 18:17 オーナー「Aやってみよう！」：フィギュアも自動で出さず候補に並べる
        words = set((load_json(os.path.join(ROOT, "data", k, "売れた検索語.json"), {}) or {}).get("語", []))
        d = load_json(os.path.join(ROOT, "data", "判定", k + "の判定.json"), {}) or {}
        sold_n = (load_json(os.path.join(ROOT, "data", k, "売れた数.json"), {}) or {}).get("語", {}) or {}
        ph = {}   # 12/19 21:01 オーナー「候補にも写真出してほしい！」：集めた候補の写真（id ごと）
        import glob as _g
        for _f in _g.glob(os.path.join(ROOT, "data", k, "候補*.json")):
            for _c in (load_json(_f, []) or []):
                if isinstance(_c, dict) and _c.get("id") and _c.get("photos"):
                    ph[_c["id"]] = _c["photos"][:3]
        seen = set()
        for x in (d.get("結果") or [])[::-1]:
            if x.get("結論") != "GO" or x.get("id") in seen or x.get("SKU") or x.get("出品") or x.get("url") in acted:   # 自動で出した品は候補に出さない
                continue
            w = x.get("検索語") or ""
            t = x.get("商品名") or ""
            if w not in words:
                continue
            if sm and (not sm.ok(w, t) or sm.other_kind(w, t)):
                continue
            seen.add(x.get("id"))
            # 12/19 12:34 オーナー「最安値かどうか書いて！売れる根拠もすべて表示して」
            comp = sorted([c for c in (x.get("競合") or []) if isinstance(c, (list, tuple)) and c and isinstance(c[0], (int, float))], key=lambda c: c[0])
            pr = float(x.get("値段") or 0)
            rank = 1 + sum(1 for c in comp if c[0] < pr)
            sn = sold_n.get(w) or {}
            out.append({"順位": rank, "最安": comp[0][0] if comp else None, "最安か": bool(comp) and pr < comp[0][0],
                        "競合": [[c[0], (c[1] if len(c) > 1 else "")] for c in comp[:8]],
                        "売れた根拠": ("Terapeak 30日で%d個売れた（%s に記録）" % (sn["個"], sn.get("日", "?"))) if sn.get("個") else "Terapeak 30日で2個以上売れた（オーナーが送ったスクショ・数は記録なし）",
                        "写真": ph.get(x.get("id")) or [], "種類": k, "url": x.get("url"), "商品名": t, "検索語": w, "仕入値": x.get("仕入値"),
                        "値段": x.get("値段"), "決め方": x.get("値段の決め方"), "利益": x.get("利益"),
                        "利益率": x.get("利益率"), "競合の数": x.get("競合の数"), "時刻": x.get("時刻"), "eBay検索": x.get("eBay検索") or ("https://www.ebay.com/sch/i.html?" + __import__("urllib.parse").parse.urlencode({"_nkw": ((x.get("英語") or {}).get("query") or t[:40]), "LH_BIN": 1, "_sop": 15, "LH_PrefLoc": 99, "_salic": 104, "LH_LocatedIn": 1}))})
    out.sort(key=lambda r: -float(r.get("利益") or 0))
    return out[:200]


def build():
    cfg = settings()
    led = read_ledger()
    w = (load_json(os.path.join(ROOT, "data", "判定", "ウォッチ数.json"), {}) or {}).get("数", {})
    v = (load_json(os.path.join(ROOT, "data", "判定", "閲覧数_30日.json"), {}) or {}).get("数", {})
    today = jst()[:10]
    items = []
    # 12/18 オーナー「在庫の欄に毎回出品した際どのような利益、利益率、発送方法、ebayのどのあたりに出したか記載して！」
    note = load_json(os.path.join(ROOT, "data", "判定", "出品時の記録.json"), {}) or {}
    split = (load_json(os.path.join(ROOT, "data", "判定", "送料を分ける.json"), {}) or {}).get("品", {})
    for r in led:
        if r["SKU"].startswith("STK-"):
            continue
        st = r.get("状態") or ""
        if st not in ("出品中", "在庫ゼロ", "売れた") and (r.get("出品日") or "")[:10] < (dt.date.today() - dt.timedelta(days=14)).isoformat():
            continue
        p = num(r.get("売値(ドル)")) or 0
        try:
            fp = floor_price(r, cfg)
            py = round(profit_yen(p, r, cfg)) if p else None
        except Exception:
            fp, py = None, None
        lid = r.get("eBayの出品ID") or ""
        items.append({"sku": r["SKU"], "lid": lid, "st": st, "t": (r.get("タイトル") or "")[:90], "p": p, "fp": fp, "py": py,
                      "c": num(r.get("仕入値(円)")), "src": src_of(r.get("仕入元URL")), "u": r.get("仕入元URL") or "",
                      "chk": (r.get("最後に仕入元を確認した日時") or "")[:16], "age": age_min(r.get("最後に仕入元を確認した日時")),
                      "d": (r.get("出品日") or "")[:10], "w": w.get(lid, 0), "v": v.get(lid),
                      # 12/15 10:12 オーナー「出品した商品関税見積り、送料見積のらんつくって！」
                      "sh": num(r.get("出品時の海外送料(円)")), "du": du_yen(p, r, cfg), "dr": num(r.get("関税率")), "pr": pr_rate(p, py, r, cfg),
                      "ln": ({k: note[r["SKU"]].get(k) for k in ("時刻", "利益", "利益率", "位置", "決め方", "送料見積", "競合の最安")} if r["SKU"] in note else None),
                      "lt": ((note.get(r["SKU"]) or {}).get("時刻") or (r.get("出品日") or "")[:10]),
                      "ship": ("🇺🇸 SpeedPAK $%.2f／他国 FedEx Economy" % split[r["SKU"]]["送料_ドル"]) if r["SKU"] in split else "🇺🇸 SpeedPAK 送料無料／他国 FedEx Economy"})
    act = [i for i in items if i["st"] == "出品中"]
    by_src = {}
    for i in items:
        if i["st"] not in ("出品中", "在庫ゼロ"):
            continue
        s = by_src.setdefault(i["src"], {"出品中": 0, "在庫ゼロ": 0, "1時間以内": 0, "いちばん古い_分": 0})
        s[i["st"]] += 1
        if i["st"] == "出品中":
            if i["age"] is not None and i["age"] <= 60:
                s["1時間以内"] += 1
            s["いちばん古い_分"] = max(s["いちばん古い_分"], i["age"] or 0)
    runs = {}
    tt = (load_json(os.path.join(ROOT, "時刻表.json"), {}) or {}).get("プログラム", {})
    for f in glob.glob(os.path.join(ROOT, "data", "実行記録", "*.json")):
        n = os.path.basename(f)[:-5]
        if n.endswith("回ごと") or "許し" in n:
            continue
        d = load_json(f, {})
        runs[n] = {"最後": d.get("最後に動いた時刻JST"), "成功": d.get("最後に成功した時刻JST"), "件数": d.get("件数"), "エラー": d.get("エラー数"),
                   "止まり判定_時間": (tt.get(n) or {}).get("止まり判定_時間")}
    jl = sorted(glob.glob(os.path.join(ROOT, "data", "判定", "記録", "*.json")))
    reasons = {}
    for f in jl[-48:]:
        d = load_json(f, [])
        for x in (d if isinstance(d, list) else d.get("結果", [])):
            k = x.get("結論", "")
            if k in ("見送り", "エラー", "GO（後回し）"):
                why = re.sub(r"（.*", "", str(x.get("理由") or x.get("エラー") or ""))[:40]
                reasons[why] = reasons.get(why, 0) + 1
    fx = load_json(os.path.join(ROOT, "data", "為替.json"), {})
    f5 = cfg.get("値付けの式_第5章", {})
    lim = load_json(os.path.join(ROOT, "data", "停止", "出品の上限.json"), {})
    sold_rows = [i for i in items if i["st"] == "売れた"]
    return {
        "時刻": jst(), "店": cfg.get("店", {}).get("セラー名", "ihdj_81"),
        "数": {"出品中": len(act), "在庫ゼロ": sum(i["st"] == "在庫ゼロ" for i in items), "売れた（最近）": len(sold_rows),
              "今日出した": sum(i["d"] == today for i in items), "売値の合計$": round(sum(i["p"] for i in act)),
              "1時間以内に仕入れ先を確認": sum(1 for i in act if i["age"] is not None and i["age"] <= 60),
              "出品の枠の残り$": lim.get("残りの金額_ドル")},
        "仕入れ先": by_src, "品": items, "仕事": runs,
        "売れそう": [dict(x, 確認=({r["SKU"]: r for r in led}.get(x.get("SKU"), {}) or {}).get("最後に仕入元を確認した日時", "")) for x in (load_json(os.path.join(ROOT, "data", "判定", "売れそう.json"), {}) or {}).get("上位", [])],
        "私の候補": (load_json(os.path.join(ROOT, "data", "判定", "私の候補.json"), {}) or {}).get("品", [])[:200],   # 12/17 10:39 オーナー「私専用候補のらんつくって！」
        "出品候補": sell_cands(),
        "改善案": (load_json(os.path.join(ROOT, "data", "判定", "改善案.json"), {}) or {}).get("品", [])[:100],
        "見送りの理由": sorted(reasons.items(), key=lambda x: -x[1])[:15],
        "為替": {"今の値": fx.get("今の値"), "使う値": fx.get("使う値"), "時刻": fx.get("時刻"), "値付けに使う": bool(f5.get("為替は毎日読んだ値")),
               "今までの値": f5.get("為替_円per米ドル")},
        "下見": {k: v for k, v in (load_json(os.path.join(ROOT, "data", "値段の調整", "為替と上限の下見.json"), {}) or {}).items() if not isinstance(v, list)},
        "設定": {"今出す売値の上限$": (tt.get("判定と出品") or {}).get("今出す売値の上限_ドル"), "利益率の上限": f5.get("利益率の上限"),
               ".99にそろえる": bool(f5.get("値段を99にそろえる")), "基準以下の上乗せ": f5.get("基準以下の上乗せ_率"),
               "メルカリの自動出品_1日": (tt.get("判定と出品") or {}).get("メルカリの自動出品_1日")},
    }


def main():
    pw = os.environ.get("DASH_PASS", "")
    os.makedirs(OUT, exist_ok=True)
    b = build()
    act = [i for i in b["品"] if i["st"] == "出品中"]
    try:
        mt = materials(act)
        ed = {"時刻": mt.get("時刻"), "品": mt.get("品", {}), "カテゴリ": mt.get("カテゴリ", {}), "カテゴリ名": mt.get("カテゴリ名", {})}
    except Exception as e:
        print("編集の材料が作れない", str(e)[:200])
        ed = {"品": {}, "カテゴリ": {}}
    # 12/15 10:18 オーナー「出品中の写真も1つ出して！どの商品出したかわかりやすいように」：在庫の品ごとに eBay の1枚目の写真
    for it in b.get("品", []):
        im = ((ed.get("品", {}).get(it.get("sku")) or {}).get("img") or [None])[0]
        if im:
            it["im"] = re.sub(r"s-l\d+\.(jpg|webp|png)", r"s-l225.\1", im)
    data = json.dumps(b, ensure_ascii=False).encode()
    edata = json.dumps(ed, ensure_ascii=False).encode()
    tpl = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dash_template.html"), encoding="utf-8").read()
    if not pw:
        print("DASH_PASS が無いので、画面は作らない（GitHub の Secret にパスワードを入れてください）")
        return 0
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    salt = os.urandom(16)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=200000).derive(pw.encode())
    for name, raw in (("data.json", data), ("edit.json", edata)):
        iv = os.urandom(12)
        ct = AESGCM(key).encrypt(iv, raw, None)
        open(os.path.join(OUT, name), "w").write(json.dumps({"s": base64.b64encode(salt).decode(), "i": base64.b64encode(iv).decode(), "c": base64.b64encode(ct).decode()}))
    open(os.path.join(OUT, "index.html"), "w", encoding="utf-8").write(tpl)
    print("画面を作った：品", data.count(b'"sku"'), "・大きさ", len(ct) // 1024, "KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
