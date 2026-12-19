"""手動で送った仕入れ先の品を、判定と出品の候補にする（12/12 09:28 オーナー「まとめて送るバー作って！仕入先から出品したい商品だすから、
手動で押した商品は見送りにしないで利益が出る状態で出品して！」）

- data/手動/受付.json（ブックマークバーのボタン → データ置き場の Issue → 受け口の workflow が書く）の URL を1つずつ開く（GitHub の中のブラウザ）。
- 商品名・値段・写真（この品の写真だけ）・説明・販売中かを読み、型番とメーカーを商品名と説明から読む。
- 読めた品は data/手動/送る待ち.json に「手動」として入れる → 判定と出品が、ふつうの見送りの線（6割・2番目＋10%・$500 後回しなど）を
  使わずに、利益の下限を割らない値段で出す。
- 読めなかった品（売り切れ・ページが無い・値段や型番が読めない・Amazon など開けない店）は data/手動/結果.json と Discord で知らせる。
"""
import json, os, re, sys, time

sys.path.insert(0, os.path.dirname(__file__))
from common import ROOT, jst, load_json, save_json, notify  # noqa: E402
from page_desc import item_desc  # noqa: E402
import flea_sweep as fs  # noqa: E402

IN_P = os.path.join(ROOT, "data", "手動", "受付.json")
Q_P = os.path.join(ROOT, "data", "手動", "送る待ち.json")
R_P = os.path.join(ROOT, "data", "手動", "結果.json")
KANA = {"ニコン": "NIKON", "キヤノン": "CANON", "キャノン": "CANON", "オリンパス": "OLYMPUS", "ソニー": "SONY", "カシオ": "CASIO",
        "セイコー": "SEIKO", "シチズン": "CITIZEN", "ボス": "BOSS", "ローランド": "ROLAND", "コルグ": "KORG", "ヤマハ": "YAMAHA",
        "パナソニック": "PANASONIC", "ペンタックス": "PENTAX", "富士フイルム": "FUJIFILM", "フジフイルム": "FUJIFILM", "リコー": "RICOH",
        "ミノルタ": "MINOLTA", "タムロン": "TAMRON", "シグマ": "SIGMA", "オーディオテクニカ": "AUDIO-TECHNICA", "マミヤ": "MAMIYA",
        "コンタックス": "CONTAX", "ライカ": "LEICA", "オメガ": "OMEGA", "テクニクス": "TECHNICS", "ケンウッド": "KENWOOD", "パイオニア": "PIONEER",
        "オリエント": "ORIENT", "ダイワ": "DAIWA", "シマノ": "SHIMANO", "アイバニーズ": "IBANEZ", "マクソン": "MAXON", "ビクター": "VICTOR",
        "シャープ": "SHARP", "東芝": "TOSHIBA", "京セラ": "KYOCERA", "コニカ": "KONICA", "ブロニカ": "BRONICA", "トプコン": "TOPCON"}


def same_seller(ph):
    """ヤフオク・Yahoo!フリマの写真のうち、1枚目と同じ出品者の場所（/users/<id>/ か /user/<id>/）の写真だけ"""
    def who(u):
        m = re.search(r"/(?:users?)/([0-9a-f]{20,})/", u)
        return m.group(1) if m else None
    first = next((who(u) for u in ph if who(u)), None)
    return [u for u in ph if not first or who(u) == first]


def src_of(u):
    for k, n in [("mercari.com", "メルカリ"), ("fril.jp", "ラクマ"), ("rakuma.rakuten", "ラクマ"), ("paypayfleamarket", "Yahoo!フリマ"),
                 ("auctions.yahoo", "ヤフオク"), ("rakuten.co.jp", "楽天"), ("shopping.yahoo", "Yahoo!"), ("amazon.co.jp", "Amazon"),
                 ("netmall.hardoff", "オフモール"), ("trefac", "トレファク")]:
        if k in u:
            return n
    return "店"


def ld_items(html):
    out = []
    for blk in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try:
            j = json.loads(blk.strip())
        except Exception:
            continue
        for x in (j if isinstance(j, list) else j.get("@graph", [j]) if isinstance(j, dict) else []):
            if isinstance(x, dict) and "Product" in str(x.get("@type")):
                out.append(x)
    return out


def read_page(pg, url):
    """1品の商品ページを読む。返事：(候補 or None, 理由)"""
    pg.goto(url, wait_until="domcontentloaded", timeout=45000)
    pg.wait_for_timeout(5000)
    t = pg.inner_text("body")[:40000]
    html = pg.content()
    if fs_blocked(t[:5000]):
        return None, "ロボットの確認・アクセス制限で開けない"
    src = src_of(url)
    if re.search(r"売り切れました|SOLD ?OUT|削除されています|この商品は削除|オークションは終了|在庫がありません|売り切れ|販売終了", t[:6000]):
        return None, "売り切れ・終了している"
    if src == "メルカリ" and "購入手続きへ" not in t:
        return None, "メルカリで「購入手続きへ」が無い（販売中でない）"
    if src == "ラクマ" and ("購入に進む" not in t or "購入申請" in t):
        return None, "ラクマで「すぐに購入」できない（購入申請の品・販売中でない）"
    ld = ld_items(html)
    name = (ld[0].get("name") if ld else "") or (re.search(r'property="og:title"\s+content="([^"]+)"', html) or [None, ""])[1]
    name = re.sub(r"\s*(by メルカリ|- メルカリ|\| ラクマ|- Yahoo!フリマ.*|- ヤフオク!.*|【楽天市場】)\s*$", "", name).strip()
    price = None
    for x in ld:
        off = x.get("offers") or {}
        off = off[0] if isinstance(off, list) and off else off
        if isinstance(off, dict) and off.get("price"):
            try:
                price = int(float(str(off["price"]).replace(",", "")))
            except ValueError:
                pass
            if "OutOfStock" in str(off.get("availability", "")) or "SoldOut" in str(off.get("availability", "")):
                return None, "売り切れ（ページのデータ）"
    if not price:
        m = re.search(r'product:price:amount"\s+content="(\d+)"', html) or re.search(r'content="(\d+)"\s+name="product:price:amount"', html) \
            or re.search(r'"price"\s*:\s*"?(\d{3,7})', html)
        price = int(m.group(1)) if m else None
    if not price:
        return None, "値段が読めない"
    photos = []
    if src == "メルカリ":
        mid = re.search(r"/item/(m\d+)", url)
        photos = re.findall(r"https://static\.mercdn\.net/item/detail/orig/photos/%s_\d+\.jpg" % (mid.group(1) if mid else "x"), html)
    elif src == "ラクマ":
        og = (re.search(r'property="og:image"\s+content="([^"]+)"', html) or [None, ""])[1]
        mi = re.search(r"img\.fril\.jp/img/(\d+)/", og)
        photos = [u for u in re.findall(r"https://img\.fril\.jp/img/\d+/l/[^\"'\s?]+", html) if not mi or "/img/%s/" % mi.group(1) in u]
    if not photos:
        for x in ld:
            im = x.get("image")
            photos += [im] if isinstance(im, str) else [i if isinstance(i, str) else (i or {}).get("url", "") for i in (im or [])]
        photos += re.findall(r'property="og:image"\s+content="([^"]+)"', html)
        if src in ("Yahoo!フリマ", "ヤフオク"):
            # 12/19 17:19 オーナー「仕入先の写真全てつかって！」：ページの下の「ほかの品」の写真まで拾っていた（GMN-014834 は24枚のうち19枚がほかの品）。
            # 判定と出品と同じ読み方（ほかの品へのリンクより前だけ）で集め、1枚目と同じ出品者（users/… の場所）の写真だけを使う
            try:
                from judge_list import more_photos
                photos = more_photos({"url": url, "title": name, "photos": []}) or photos
            except Exception:
                pass
            photos = same_seller(photos)
    seen, ph = set(), []
    for u in photos:
        u = u.replace("\\u002F", "/").split("?")[0] if "mercdn" in u or "fril.jp" in u else u.replace("\\u002F", "/")
        if u.startswith("http") and u not in seen:
            seen.add(u)
            ph.append(u)
    if not ph:
        return None, "写真が読めない"
    desc = item_desc(pg, t, html)
    t2 = " ".join([v for k, v in KANA.items() if k in name + desc[:300]] + [name, desc[:300]])
    hit = fs.match(name, MS) or fs.match(t2, MS)
    if hit:
        h = hit[0] if isinstance(hit, list) else hit
        maker, model = h["maker"], h["model"]
    else:
        g = fs.guess_model(t2)
        if not g:   # 12/15 09:02 オーナー「はい」：型番が無い品は、Gemini で英語の名前にして同じ品と比べる道（手動の型番なし）へ
            if len(ph) < 1:
                return None, "写真が読めない"
            return {"id": "手:" + url, "url": url, "title": name, "price": price, "photos": ph[:24], "説明": desc, "src": src,
                    "t": time.time(), "手動": True, "型番なし": True}, ""
        maker, model = g
    return {"id": "手:" + url, "url": url, "title": name, "price": price, "photos": ph[:24], "説明": desc, "メーカー": maker, "型番": model,
            "src": src, "cap": 0, "ratio": 1.0, "t": time.time(), "手動": True}, ""


def fs_blocked(t):
    return bool(re.search(r"ロボットではありません|unusual traffic|アクセスが集中|Access Denied|captcha|Are you a human", t, re.I))


if __name__ == "__main__":
    inbox = [a for a in load_json(IN_P, []) if not re.search(r"claude\.ai|github\.com|anthropic\.com", a.get("url", ""))]
    if not inbox:
        print("【手動の受付】待ちなし")
        sys.exit(0)
    raw = (fs.gas_get_models() or {"models": []})["models"]
    MS = fs.compile_models(raw)
    fs.MAKERS |= {str(x.get("maker", "")).upper() for x in raw if x.get("maker")} | set(KANA.values())
    q = {c["id"]: c for c in load_json(Q_P, [])}
    NQ_P = os.path.join(ROOT, "data", "手動", "型番なし", "候補.json")
    nq = {c["id"]: c for c in load_json(NQ_P, [])}
    res = load_json(R_P, [])
    ok, ng = [], []
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(locale="ja-JP", user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
        for i, a in enumerate(inbox):
            u = a["url"]
            if i:
                time.sleep(6)
            if src_of(u) == "Amazon":
                c, why = None, "Amazon は GitHub から開けない（パソコンの定期タスクで集める品）"
            else:
                try:
                    c, why = read_page(pg, u)
                except Exception as e:
                    c, why = None, "ページを開けない：%s" % type(e).__name__
            if c and a.get("オーナーの値段_円"):   # 12/19 20:54 オーナーが出品候補で決めた金額
                c["オーナーの値段_円"] = a["オーナーの値段_円"]
            if c and c.get("型番なし"):
                nq[c["id"]] = c
                ok.append("・%s ¥%s（%s・型番なし → 英語の名前で判定）" % (c["title"][:40], format(c["price"], ","), c["src"]))
            elif c:
                q[c["id"]] = c
                ok.append("・%s %s ¥%s（%s）" % (c["メーカー"], c["型番"], format(c["price"], ","), c["src"]))
            else:
                ng.append("・%s：%s" % (u[:80], why))
            res.append({"受付": a.get("受付", ""), "url": u, "結果": "候補にした" if c else "できなかった", "理由": why,
                        "型番": (c.get("型番") or "型番なし") if c else "", "時刻": jst()})
        b.close()
    save_json(Q_P, sorted(q.values(), key=lambda c: -c["t"]))
    os.makedirs(os.path.dirname(NQ_P), exist_ok=True)
    save_json(NQ_P, sorted(nq.values(), key=lambda c: -c["t"])[:300])
    save_json(R_P, res[-500:])
    save_json(IN_P, [])
    msg = "【手動の出品】受け付けた %d品 → 候補にした %d品・できなかった %d品" % (len(inbox), len(ok), len(ng))
    if ok:
        msg += "\n次の判定と出品で、利益の下限を割らない値段で出します：\n" + "\n".join(ok[:20])
    if ng:
        msg += "\nできなかった：\n" + "\n".join(ng[:20])
    print(msg)
    notify(msg)
    print("新しい候補", sum(1 for x in ok if "型番なし" not in x))
    print("型番なしの候補", sum(1 for x in ok if "型番なし" in x))
