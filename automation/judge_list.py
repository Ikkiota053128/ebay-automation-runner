"""判定と出品（GitHubだけで）：店の地引網の「送る待ち」から、GitHub が判定（利益・送料・eBayの相場・GO）と出品データ作りをして、そのまま出品する。

- 1回に見る数は 時刻表 の「1回に判定する上限_件」。同じ型番は1回に1品（一番安い仕入値）。もう出品中の型番は出さない（台帳・この回）。
- カテゴリは eBay の同じ型番の競合のカテゴリ（多数決・半分以上）。決めてある種類（カメラ・時計・レンズ・エフェクター…）だけ扱う。
  それ以外・競合が2件未満・状態が読めない品は「GASへ」（店の地引網が今までどおり GAS に送る）。
- 重さ・箱・タイトルの言葉・項目は、種類ごとに GAS で出した実績の値（data/判定/種類.json）。送料は FedEx の表。
- 値段・利益の条件は judge.py（GAS の quotePrice_ と同じ）。
- 時刻表の「実行」が false の間は影の運転（判定と出品データを記録するだけ）。本番の最初はカナリア。
- 出した品は台帳に1行・GAS へ kind=ghnew（「GASにv664」が true のときだけ）。GAS の出品一覧に載り、GAS が同じ型番を出さない。
- 検索（Browse）の残りが「Browseの残りの下限」より少ないときは止める（GAS の分を残す）。
"""
import math, collections, datetime as dt, json, os, re, statistics, sys, time, urllib.parse
import title_make
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (list_fee, cur_fx, tidy_price, no_gas, best_offer_terms, hand_only, ROOT, Ebay, EbayError, err_text, now, jst, settings, timetable, notify, read_ledger, save_ledger, write_run,
                    mark_started, load_json, save_json, browse_stopped, browse_stop, listing_limit_stopped, listing_limit_stop, listing_limit_left, listing_limit_spend,
                    is_limit_error)
from price_adjust import model_of
import judge
from bulk_list import build, list_one, location_key, mkey, same_model
from stock_watch import kind_of
from shop_sweep import bad_shop

NAME = "判定と出品"
HERE = os.path.dirname(os.path.abspath(__file__))
BRAND_JA = {"カシオ": "Casio", "ソニー": "Sony", "シチズン": "Citizen", "セイコー": "Seiko", "キヤノン": "Canon", "キャノン": "Canon",
            "ニコン": "Nikon", "オリンパス": "Olympus", "ペンタックス": "Pentax", "パナソニック": "Panasonic", "富士フイルム": "Fujifilm",
            "フジフイルム": "Fujifilm", "リコー": "Ricoh", "ボス": "BOSS", "ローランド": "Roland", "ヤマハ": "Yamaha", "シマノ": "Shimano",
            "ダイワ": "Daiwa", "タムロン": "Tamron", "シグマ": "Sigma", "オーディオテクニカ": "Audio-Technica", "デノン": "Denon",
            # 11/28：タイトルにカタカナのブランドが残った（アルパイン MRV-F304）ので足した
            "アルパイン": "Alpine", "ケンウッド": "Kenwood", "パイオニア": "Pioneer", "カロッツェリア": "Carrozzeria", "コルグ": "Korg",
            "テクニクス": "Technics", "オンキヨー": "Onkyo", "オンキョー": "Onkyo", "ケンコー": "Kenko", "コニカ": "Konica", "ミノルタ": "Minolta",
            "マミヤ": "Mamiya", "コンタックス": "Contax", "ライカ": "Leica", "オメガ": "Omega", "ティアック": "TEAC", "アイワ": "Aiwa",
            "ビクター": "Victor", "シャープ": "Sharp", "東芝": "Toshiba", "日立": "Hitachi", "三菱": "Mitsubishi", "マクセル": "Maxell",
            "アイバニーズ": "Ibanez", "ズーム": "Zoom", "エレクトロハーモニクス": "Electro-Harmonix", "アブガルシア": "Abu Garcia",
            "グランドセイコー": "Grand Seiko", "オリエント": "Orient", "ハミルトン": "Hamilton", "ティソ": "Tissot", "ゼンハイザー": "Sennheiser",
            "トキナー": "Tokina", "ニッシン": "Nissin", "ジーショック": "Casio", "ルミックス": "Panasonic", "エプソン": "Epson"}
KEEP_CAPS = {"BOSS", "MXR", "TEAC", "AKAI", "JVC", "TDK", "SMC", "EHX"}
NO_GAS = ("ラクマ", "Amazon", "メルカリ")   # 11/24 09:45 オーナー「絶対Amazon，楽天ラクマ全ての工程GAS使わないで！」
COND_DESC = "Used. NOT TESTED - we have not tested this item and its function is not confirmed. Please judge from the photos."


def brand_of(maker):
    m = str(maker or "").strip()
    if m in BRAND_JA:
        return BRAND_JA[m]
    if re.search(r"[ぁ-んァ-ヶー一-龥]", m):   # 日本語のブランド名はタイトルに入れない（英語が分からなければ出さない）
        raise RuntimeError("ブランド名が日本語のまま（%s）・英語の名前が分からない" % m)
    if m.upper() in KEEP_CAPS:
        return m.upper()
    return m[:1].upper() + m[1:].lower() if m.isupper() or m.islower() else m


def photos_of(c):
    out = []
    for u in c.get("photos") or []:
        u = str(u)
        if "item-shopping.c.yimg.jp/i/" in u:   # Yahoo! の小さい画像 → 600px
            u = re.sub(r"/i/[a-z]/", "/i/z/", u)   # 12/19 17:40 オーナー：いちばん大きい 1000×1000（n は 900）
        if u.startswith("https://") and u not in out:
            out.append(u)
    return out[:24]


BAD_CAT = re.compile(r"part|accessor|case|bag|strap|cable|charger|battery|book|manual|video game|game|toy|figure|doll|card|"
                     r"amplifier|speaker|furniture|guitar$|bass$|drum|keyboard|piano|tripod|stand|autres|sonstiges|animation|automation|bicycle|cycling", re.I)


OK_AUTO_CAT = re.compile(r"Camera|Lens|Flash|Camcorder|Viewfinder|Watch|Reel|Lure|Bait|Guitar|Effect|Pedal|Flanger|Chorus|Delay|Distortion|Overdrive|"
                         r"Compressor|Phaser|Fuzz|Wah|Tuner|Looper|Synthesizer|Sampler|Drum Machine|Headphone|Earbud|iPod|MP3|Cassette Player|"
                         r"MiniDisc Recorder|Personal CD|Walkman|Calculator|Shaver|Mini Speaker|Audio Dock|Binocular|Light Meter", re.I)


def auto_kind(cat, kinds):
    """決めてある種類に無いカテゴリ：名前は eBay のカテゴリ名、重さと箱は前に出した実績（型番の実績）のそのカテゴリで一番多い値、
    無ければ安全側の 1,200g・26x20x16（送料を多めに見る）。付属品・ゲーム・大きい物のカテゴリは扱わない"""
    name = judge.CAT_NAMES.get(cat, "")
    if not cat or not name or BAD_CAT.search(name):
        return None
    # 12/05 13:56 オーナー「商品詳細本当にこれが全て？」：デジカメが「工具」・時計が「モーター」「ベルト」・カメラが「ドレス」などの
    # 店と関係ないカテゴリで出ていた（型番の文字が同じ別の品のカテゴリを拾った）。店の品のカテゴリ名のときだけ自動で使う
    if not OK_AUTO_CAT.search(name):
        return None
    profs = load_json(os.path.join(ROOT, "data", "判定", "型番の実績.json"), {})
    pk = collections.Counter((p["重さ_g"], p["箱"]) for p in profs.values() if str(p.get("カテゴリ")) == cat and p.get("発送") == "FedEx").most_common(1)
    w, bx = pk[0][0] if pk else (1200, "26x20x16")
    word = re.sub(r"\s*&.*$|\s*\(.*\)$", "", name).strip()
    word = re.sub(r"s$", "", word) if len(word) > 4 and not word.endswith("ss") else word
    return {"名前": "自動：" + name, "言葉": word[:30], "重さ_g": int(w), "箱": bx, "項目": ["Type"], "手数料率": 0.1742, "関税率": 0.15,
            "ポリシー": {"発送": "327189638011", "支払い": "318927569011", "返品": "318925133011"}}


_IPW = None


def ip_bad(title):
    global _IPW
    if _IPW is None:
        _IPW = [w for w in load_json(os.path.join(ROOT, "data", "判定", "IPの辞書.json"), []) if w["段階"] != "注意（条件つきで出品可）"]
    t = str(title or "").lower()
    for w in _IPW:
        if re.search(r"(?<![a-z])" + re.escape(w["言葉"].lower()) + r"(?![a-z])", t):
            return w["言葉"]
    return ""


def gas_cands():
    """GAS が見つけた候補（仕入れ先の検索結果の ✅ 上限以内・v667 page=ghcands）を、型番リストで型番を読んで候補にする"""
    try:
        import urllib.parse, urllib.request
        from flea_sweep import gas_get_models, compile_models, match
        url, tok = os.environ.get("GAS_WEBAPP_URL", "").strip(), os.environ.get("GAS_SEND_TOKEN", "").strip()
        if not (url and tok):
            return []
        q = url + "?" + urllib.parse.urlencode({"page": "ghcands", "token": tok, "hours": 48})
        d = json.loads(urllib.request.urlopen(urllib.request.Request(q, headers={"User-Agent": "ebay-automation"}), timeout=120).read().decode("utf-8"))
        raw = (gas_get_models() or {"models": []})["models"]
        ms = compile_models(raw)
        # 11/21 19:04 オーナー「教科書の人はこれを自動化してる！私のショップもやって！規約は承知済み」：
        # メルカリの品は、型番リストに無くても、メーカー名と型番らしい文字が読めれば判定する（フリマのリスト外と同じ guess_model）
        import flea_sweep as _fs
        _fs.MAKERS |= {str(x.get("maker", "")).upper() for x in raw if x.get("maker")}
        kana = {"ニコン": "NIKON", "キヤノン": "CANON", "キャノン": "CANON", "オリンパス": "OLYMPUS", "ソニー": "SONY", "カシオ": "CASIO",
                "セイコー": "SEIKO", "シチズン": "CITIZEN", "ボス": "BOSS", "ローランド": "ROLAND", "コルグ": "KORG", "ヤマハ": "YAMAHA",
                "パナソニック": "PANASONIC", "ペンタックス": "PENTAX", "富士フイルム": "FUJIFILM", "フジフイルム": "FUJIFILM", "リコー": "RICOH",
                "ミノルタ": "MINOLTA", "タムロン": "TAMRON", "シグマ": "SIGMA", "オーディオテクニカ": "AUDIO-TECHNICA", "マミヤ": "MAMIYA",
                "コンタックス": "CONTAX", "ライカ": "LEICA", "オメガ": "OMEGA", "テクニクス": "TECHNICS", "ケンウッド": "KENWOOD", "パイオニア": "PIONEER"}
        out = []
        for it in d.get("items", []):
            hit = match(it["title"], ms)
            if not hit and "mercari.com" in str(it.get("url", "")) and it.get("price"):
                t2 = " ".join([v for k, v in kana.items() if k in it["title"]] + [it["title"], str(it.get("desc", ""))[:300]])
                g = _fs.guess_model(t2)
                if g:
                    hit = {"maker": g[0], "model": g[1]}
            if not hit or not it.get("price"):
                continue
            m = hit[0] if isinstance(hit, list) else hit
            out.append({"id": "gas:" + it["url"], "title": it["title"], "price": int(it["price"]), "url": it["url"],
                        "photos": [u for u in str(it.get("thumb", "")).split("\n") if u.startswith("http")],
                        "型番": m["model"], "メーカー": m["maker"], "src": re.sub(r"（.*$", "", it.get("site", "GAS")) or "GAS", "cap": int(it.get("cap") or 0)})
        return out
    except Exception as e:
        print("GASの候補を読めなかった：", type(e).__name__)
        return []


SELLER_RX = re.compile(r"images\.auctions\.yahoo\.co\.jp/image/[^/]+/[^/]+/users?/([0-9a-f]{32,64})/")


def same_seller(ph, html, c):
    """Yahoo!フリマ・ヤフオクの写真を、この品の出品者の写真だけにする（ほかの出品者の写真は外す）"""
    if not any(SELLER_RX.search(u) for u in ph):
        return ph
    main = None
    # この品の出品者は、商品ページの og:image（この品の1枚目）で決める。検索の一覧から来た写真（photos_of）は、ほかの品の写真のことがあるので後回し
    for u in re.findall(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', html or "") + \
            re.findall(r'<meta[^>]+content="([^"]+)"[^>]+property="og:image"', html or "") + photos_of(c):
        m = SELLER_RX.search(u)
        if m:
            main = m.group(1)
            break
    if not main:
        return ph[:1]   # 出品者が分からないときは1枚目だけ（混ぜない）
    return [u for u in ph if (SELLER_RX.search(u) or [None, None])[1] == main]


# 日本らしい品の目印（11/28 オーナー）：国内向けの品・日本製・国内モデルの型番（セイコー SB…/SA…、カシオ・シチズンの …J/…JF/…JR など）
# 11/28 10:44 オーナー「デカ重そうな商品出品やめて」：カーオーディオ・アンプ・スピーカー・据え置きの CD/レコード/デッキ・コンポ・大きい鍵盤
# 自転車の部品（シマノはリールのメーカーとして型番リストにあるので、型番の形と言葉で外す。11/29 18:05 オーナー「なぜ出品した？」）
# 12/15 08:34 オーナー「カメラ、時計すべて出品停止して」・08:42「はい」：手動で送った品も、カメラ・レンズ・時計は出さない
CAM_WATCH = re.compile(r"カメラ|デジカメ|一眼|ミラーレス|レンズ|ビデオカメラ|ハンディカム|camcorder|handycam|camera|lens\b|"
                       r"cyber-?shot|coolpix|lumix|powershot|ixy|finepix|exilim|腕時計|時計|(?<!妖怪)ウォッチ|(?<!yo-kai )watch|g-?shock|baby-?g|"
                       r"セイコー|seiko|シチズン|citizen|カシオ.*(時計|ウォッチ)|オリエント|orient", re.I)


BIKE = re.compile(r"自転車|ロードバイク|クロスバイク|MTB|マウンテンバイク|カセットスプロケット|スプロケット|ディレイラー|ディレーラー|クランク|チェーンリング|ブレーキ|シフター|STIレバー|ハブ|ホイール|ボトムブラケット|ペダル|デュラエース|DURA-?ACE|アルテグラ|ULTEGRA|ティアグラ|TIAGRA|クラリス|CLARIS|DEORE|デオーレ", re.I)
BIKE_MODEL = re.compile(r"(BR|RD|FD|ST|FC|CS|WH|SL|PD|BL|SM|HB|FH|CN|BB|SG|MT)-?[A-Z]{0,2}\d", re.I)
HEAVY = re.compile(r"カーオーディオ|カーナビ|カーステ|カーアンプ|パワーアンプ|プリメイン|アンプ|スピーカー|サブウーファー|ウーファー|ウーハー|レコードプレーヤー|ターンテーブル|"
                   r"カセットデッキ|デッキ|コンポ|レシーバー|チューナー|CDプレーヤー|CDプレイヤー|DVDプレーヤー|ブルーレイ|シンセサイザー|キーボード|電子ピアノ|ミキサー|"
                   r"1DIN|2DIN|１DIN|２DIN|car audio|amplifier|subwoofer|speakers?\b|turntable|receiver|cassette deck|synthesizer|keyboard", re.I)
from judge_list_rules import BIG_ALWAYS  # 12/05 06:04 オーナー「出品しないで！」（ラジカセ）
LIGHT = re.compile(r"ポータブル|ウォークマン|walkman|portable|ヘッドホンアンプ|ポタアン|イヤホン|ヘッドホン|ミニキーボード|volca|リズムマシン|エフェクター|ペダル|"
                   r"ワイヤレススピーカー|bluetoothスピーカー|ポケット|小型|カメラ|レンズ|時計", re.I)
DIGI = re.compile(r"デジタルカメラ|デジカメ|コンパクトカメラ|コンデジ|ミラーレス|Cyber-?shot|COOLPIX|IXY|PowerShot|FinePix|LUMIX|EXILIM|CAMEDIA|Optio|Caplio|digital camera", re.I)
WORKING = re.compile(r"動作確認済|動作品|動作良好|完動|通電・?動作確認|テスト済|tested", re.I)
JP_ONLY = re.compile(r"国内正規|国内モデル|国内仕様|日本製|日本国内|Made in Japan|MADE IN JAPAN|JDM|逆輸入でない", re.I)
JP_MODEL = re.compile(r"^(SB[A-Z]{2}\d{3}|SA[A-Z]{2}\d{3})|[-0-9](J|JF|JR|JP|JA)$", re.I)


def rk_img(u):
    """楽天の写真のアドレスを、読める形にする（11/25 07:45 オーナー「最近読み取れない商品画像が出品されるのはなぜ？」）。
    元の大きさ（?_ex なし）→ image.rakuten.co.jp の元の写真 → ?_ex=700x700 の順に試し、GET で画像が返ったものを使う。どれもだめなら空"""
    import urllib.request
    if not u.startswith("https://"):
        return ""
    base = u.split("?")[0]
    cands = [base]
    m = re.match(r"https://thumbnail\.image\.rakuten\.co\.jp/@0_mall/(.+)$", base)
    if m:
        cands.append("https://image.rakuten.co.jp/" + m.group(1))
    cands.append(base + "?_ex=700x700")
    for x in cands:
        try:
            with urllib.request.urlopen(urllib.request.Request(x, headers={"User-Agent": "Mozilla/5.0"}), timeout=15) as f:
                if (f.headers.get("Content-Type") or "").startswith("image/") and len(f.read(4000)) >= 3000:
                    return x
        except Exception:
            continue
    return ""


def more_photos(c):
    """Yahoo!ショッピングは、APIの写真が1枚だけ。商品ページ（GitHub から読める）から同じ商品の写真（_1, _2 …）を集める。楽天のページは読めない"""
    ph = photos_of(c)
    # 11/22 7:52 オーナー「仕入れ先の写真はすべて取得して」：3枚あっても止めずに、商品ページの写真を全部集める（eBay の上限24枚まで）
    if "store.shopping.yahoo.co.jp" not in c.get("url", ""):   # ほかの店・フリマ・ヤフオク：商品ページの JSON-LD とヤフオクの画像から集める（メルカリは見ない）
        if hand_only(c.get("url")):
            return ph
        if "item.rakuten.co.jp" in c.get("url", ""):
            ph = [x for x in (rk_img(u) for u in ph) if x]   # 地引網の写真のアドレスも、読める形に直す（読めないものは外す）
            # 11/21 18:47 オーナー「1 → 2 → 3」：楽天は公式API（itemCode）の写真（mediumImageUrls・最大3枚）を、元の大きさ（?_ex= を外す）で使う。ページは開かない
            try:
                from stock_watch import rakuten_item
                it = rakuten_item(c["url"], c.get("title") or c.get("name") or "")
                for u in (it or {}).get("mediumImageUrls") or []:
                    u = (u.get("imageUrl") if isinstance(u, dict) else u) or ""
                    u = rk_img(u)   # 11/25：?_ex を外すと 404 になる店がある（読めない写真で出品していた）。読める形を確かめて使う
                    if u and u not in ph:
                        ph.append(u)
            except Exception:
                pass
            return ph
        try:
            from stock_watch import fetch
            from store_sweep import ld_product
            from flea_sweep import IMG_RX
            code, html = fetch(c["url"])
            if code == 200:
                # 11/20 9:41 オーナー「A→Bでお願い」：Yahoo!フリマ・ヤフオクの写真は、画像の中継（auc-pctr など）や JSON の中（\u002F）にあって
                # 今までの読み方では拾えなかった。中継の後ろの元の写真のアドレスも拾う
                html = html.replace("\\u002F", "/").replace("\\/", "/")
                # 11/22：ほかの品（おすすめ・この出品者のほかの品）の写真を拾わないように、ページの中で
                # 「ほかの品へのリンク」が最初に出てくる所より前だけを見る（この品の写真はページの上の方にまとまっている）
                if re.search(r"paypayfleamarket|auctions\.yahoo", c.get("url", "")):
                    own = (re.search(r"/(?:item|auction)/([a-z]?\d{6,})", c.get("url", "")) or [None, ""])[1]
                    for mm in re.finditer(r"(?:/item/|/jp/auction/)([a-z]?\d{6,})", html):
                        if mm.group(1) != own and mm.start() > 3000:
                            html = html[:mm.start()]
                            break
                for m in re.findall(r"(?:https?:)?//?(?:[a-z0-9\-]+\.c\.yimg\.jp/(?:i/)?)?(auctions\.c\.yimg\.jp/images\.auctions\.yahoo\.co\.jp/image/[^\"'?\s<>]+?\.(?:jpe?g|png))", html, re.I):
                    u = "https://" + m
                    if u not in ph:
                        ph.append(u)
                for u in re.findall(r"https://[a-z0-9\-\.]*paypayfleamarket[a-z0-9\-\.]*\.(?:yimg\.jp|yahoo\.co\.jp)/[^\"'\s<>]+?\.(?:jpe?g|png|webp)", html, re.I):
                    if not re.search(r"icon|logo|banner|avatar|profile|noimage|blank", u, re.I) and u not in ph:
                        ph.append(u)
                p = ld_product(html) or {}
                ho = [u for u in re.findall(r"https://[a-z0-9\-]+\.imageflux\.jp/[^\"'\s)]+\.(?:jpe?g|png|webp)[^\"'\s)]*", html)
                      if not re.search(r"blankimg|noimage|icon|logo|banner|/portal/", u) and int((re.search(r"w=(\d+)", u) or [0, 9999])[1]) >= 600]
                for u in (p.get("photos") or []) + IMG_RX.findall(html) + ho:
                    if u.startswith("https://") and u not in ph:
                        ph.append(u)
                # 11/22 オーナー「写真はすべて」で見つけた間違い：Yahoo!フリマ・ヤフオクのページには、ほかの出品者の品（おすすめ）の写真も入っている。
                # 写真のアドレスの users/<出品者の印> が、この品の1枚目（og:image）と同じ写真だけを残す
                ph = same_seller(ph, html, c)
        except Exception:
            pass
        return ph[:24]
    try:
        from stock_watch import fetch
        code, html = fetch(c["url"])
        if code != 200:
            return ph
        m = re.search(r"/i/[a-z]/([A-Za-z0-9\-]+_[A-Za-z0-9\-]+)", ph[0]) if ph else None
        base = m.group(1) if m else ""
        if not base:   # 写真がまだ無いとき：URL の 店/商品コード.html から（ほかの商品の写真を拾わない）
            mm = re.search(r"store\.shopping\.yahoo\.co\.jp/([^/]+)/([^/.?]+)\.html", c.get("url", ""))
            base = "%s_%s" % (mm.group(1), mm.group(2)) if mm else None
        if base is None:
            return ph
        for u in re.findall(r"https://item-shopping\.c\.yimg\.jp/i/[a-z]/([A-Za-z0-9_\-]+)", html):
            if not (u == base or u.startswith(base + "_")):
                continue
            uu = "https://item-shopping.c.yimg.jp/i/z/" + u
            if uu not in ph:
                ph.append(uu)
        return ph[:24]
    except Exception:
        return ph


tt_title = {}


def make_payload(c, kind, cat, cond, price, fp, ship, sku):
    brand, model = brand_of(c["メーカー"]), c["型番"]
    cw = "New" if cond < 3000 else ""   # 12/17 08:07：タイトルに Used を書かない
    title = re.sub(r"\s+", " ", "%s %s %s %s From Japan" % (brand, model, kind["言葉"], cw)).strip()[:80]
    html = open(os.path.join(HERE, "desc_template.html"), encoding="utf-8").read()
    # 11/21 13:07 オーナー「1と3」：仕入れ先の状態の説明を読んで英語の「Condition notes」にし、eBay の状態の説明の欄にも入れる
    try:
        import cond_note
        _src = cond_note.source_text(c)
        cn = cond_note.notes(_src, c.get("title", ""))
        cn["_src"] = _src
    except Exception:
        cn = {"notes": [], "func": "", "box": ""}
    # 12/08 04:21 オーナー「今後こういった商品は出さないようにして！できるだけ返品されづらく、売れやすい商品を」：ジャンク・動作未確認・不具合の品は出さない
    try:
        from judge_list_rules import junk_reason
        _jr = junk_reason(c.get("title", ""), cn.get("_src", ""))
    except Exception:
        _jr = ""
    if _jr and not c.get("手動"):   # 12/15 08:57 手動の品は出す（状態は仕入れ先の表示に合わせる）
        raise RuntimeError("返品されやすい品（仕入れ先に「%s」）なので出さない" % _jr)
    # 12/14 09:49 オーナー「ガラケーもいれて」：日本の携帯は SIM フリー（SIM ロック解除済み）の品だけ。赤ロム・利用制限△×は出さない
    if str(cat) == "9355":
        _tx = "%s %s" % (c.get("title", ""), cn.get("_src", ""))
        if re.search(r"赤ロム|利用制限\s*[:：]?\s*[×✕xX△▲]|制限\s*[×✕△]|判定\s*[×✕△]|SIMロック(あり|有)|ロック解除(不可|なし|されていません)", _tx):
            raise RuntimeError("携帯：赤ロム・利用制限△×・SIMロックありは出さない")
        if not re.search(r"SIM\s*フリー|SIMフリー|SIM\s*ロック\s*解除|ロック解除済|SIM\s*free|unlocked", _tx, re.I):
            raise RuntimeError("携帯：SIMフリー（SIMロック解除済み）と書いていないので出さない")
    # 12/08 04:22 オーナー「状態も合わせて」：中古の状態を仕入れ先の表示に合わせる（良く書く側には変えない）
    if cond >= 3000:
        try:
            from judge_list_rules import cond_grade, allowed_conds, fit_cond
            _g = cond_grade(c.get("title", ""), cn.get("_src", ""))
            if _g and _g > cond:
                from common import Ebay as _Eb
                cond = fit_cond(_g, allowed_conds(_Eb(), cat))
        except Exception:
            pass
    # 11/30 07:19 オーナー「付属品が付いている場合、付属品を送料込みで計算して！」：説明まで読んで付属品の分の箱・重さで送料を出し直す。
    # 送料が上がって最低利益の値段に届かなければ出さない（値段は判定のときの教科書の値付けのまま）。
    _photo_acc = ""
    if tt_title.get("写真で付属品"):   # 11/30 07:43 オーナー「全てやって！」：写真にだけ写っているバッグ・ケース・箱を、無料の画像AI（CLIP）で見つける
        try:
            import photo_acc
            c["_photos"] = c.get("_photos") or photos_of(c)
            _photo_acc = photo_acc.detect(c["_photos"], only=photo_acc.BIG_ONLY)["言葉"]
        except Exception:
            _photo_acc = ""
    _w, _bx, _acc = judge.acc_pack(kind["重さ_g"], kind["箱"], (c.get("title", "") or "") + " " + (cn.get("_src") or ""), en_text=_photo_acc)
    _ship2 = judge.ship_fedex(_w, _bx, load_json(os.path.join(ROOT, "data", "判定", "送料表.json"), {}).get("FedEx") or {}) if _acc else ship
    if _ship2 is None:
        raise RuntimeError("付属品を入れるとFedExで送れない大きさ（%s）" % "・".join(_acc))
    if _ship2 > ship:
        k = 1 - list_fee(kind.get("手数料率", 0.1742)) - judge.fee_extra() - float(kind.get("関税率", 0.15))
        fp = round(fp + (_ship2 - ship) / (152 * k), 2)
        if price < fp:
            raise RuntimeError("付属品（%s）の分の送料 %d円→%d円 で最低利益の値段 $%.2f に届かない" % ("・".join(_acc), ship, _ship2, fp))
        ship = _ship2
    c["_ship"], c["_pack"] = ship, (_w, _bx)
    # 11/23 19:26 オーナー「OK」：タイトルを教科書の形に（ブランド＋型番＋種類＋状態＋付属品＋From Japan・80文字まで）・型番を仕入れ先と照合
    if tt_title.get("教科書のタイトル"):
        import title_make
        if not title_make.check_model(model, c.get("title", ""), cn.get("_src", "")):
            raise RuntimeError("型番が仕入れ先の商品名・説明と合わない（%s）" % model)
        # 11/23 20:40：状態と付属品は仕入れ先の「商品名」だけから（店のページの説明にはランクの一覧表や「ジャンク」の案内があり、まちがえる）
        nm = c.get("title", "")
        title = title_make.build(brand, model, kind["言葉"], cond, cond_note.notes("", nm), nm)
        if cond >= 3000 and title_make.is_working(cn, nm):   # 11/28 09:27 オーナー：仕入れ先が動作確認済みなら必ず Tested Working
            title = title_make.add_working(title)
    func = "New item." if cond < 3000 else (cn["func"] or "Not tested. Please check the photos.")
    nts = [] if cond < 3000 else cn["notes"]
    def esc(x):
        return str(x).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    html = (html.replace("{{TITLE}}", title).replace("{{BRAND}}", brand).replace("{{MODEL}}", model)
            .replace("{{COND}}", "New" if cond < 3000 else "Used")
            .replace("{{FUNC}}", esc(func))
            .replace("{{NOTES}}", esc("; ".join(nts)) if nts else "Please check the photos.")
            .replace("{{INCLUDED}}", esc(cn["box"]) if cn.get("box") else "Only the items in the photos"))
    vals = kind.get("項目の値") or {}
    def aval(k):
        v = vals.get(k, "Does not apply")
        if v == "{型番}":
            return model
        if v == "{競合}":   # 12/14 09:49：型番で決まる必ず入れる項目（携帯の Storage Capacity など）は、同じ型番の競合2品以上・3分の2以上が同じ値のときだけ
            got = _comp_aspect(brand, model, cat, k)
            if not got:
                raise RuntimeError("%s が同じ型番の競合から分からない（必ず入れる項目）" % k)
            return got
        if v == "{接続}":   # 11/23：ヘッドホンの Connectivity（必ず入れる項目）
            return "Wireless" if re.search(r"TW|BT|Bluetooth|Wireless|ワイヤレス", "%s %s" % (model, c.get("title", "")), re.I) else "Wired"
        if v == "{色}":   # 11/23：ヘッドホンの Color（必ず入れる項目）。商品名に色が1つだけのときだけ
            from title_make import colors_in
            cs = colors_in(c.get("title", ""))
            if len(cs) != 1:
                raise RuntimeError("色が商品名から分からない（ヘッドホンは色が必ず要る）")
            return cs.pop()
        return v
    asp = [["Brand", brand], ["Model", model]] + [[k, aval(k)] for k in kind["項目"]]   # 12/05 21:04 古い発送の欄は入れない
    # 11/25 07:22 オーナー「今後出品する際80字ギリギリタイトルにして！ちゃんと教科書通り進めて！これは、ルールブックに入れて！絶対変えないで」：
    # 教科書の形のまま、項目の値と仕入れ先の商品名の本当の言葉だけで80文字に近づける（title_fill.fill）
    if tt_title.get("教科書のタイトル"):
        try:
            import title_fill
            _ad = {}
            for k, v in asp:
                _ad.setdefault(k, []).append(v)
            _t0 = title
            title = title_fill.fill(title, _ad, c.get("title", ""), judge.COMP_TITLES.get(judge.norm(model), [])) or title
            if title != _t0:
                html = html.replace(">%s<" % _t0, ">%s<" % title)
        except Exception:
            pass
    _pw, _pb = c.get("_pack") or (kind["重さ_g"], kind["箱"])
    w, (l, wd, h) = _pw, sorted([float(x) for x in _pb.split("x")], reverse=True)
    pol = dict(kind.get("ポリシー") or {})
    # 発送まで日数がかかる店（11/18 21:46 オーナー）と、個人の1点物（メルカリ・ラクマ・Yahoo!フリマ・ヤフオク・12/07 22:45 オーナー「やっぱり発送10日にして！」）：発送10営業日
    # 12/07 22:47 オーナー「全て設定変えて！早めに！楽天市場、Yahooショッピングも！」：どの仕入れ先の品も発送10営業日
    if True:
        p10 = load_json(os.path.join(ROOT, "data", "判定", "発送10日のポリシー.json"), {}).get("id")
        if not p10:
            raise RuntimeError("発送10日のポリシーがまだ無い（policy_10d.py）")
        pol["発送"] = p10
        html = html.replace("3 business days", "10 business days")
    pl = {"sku": sku, "title": title_make.no_waste(title), "description": html, "categoryId": cat, "conditionId": cond, "aspects": asp,
          "imageUrls": c.get("_photos") or photos_of(c), "quantity": 1, "price": price, "ean": "",
          "policies": {"fulfillment": pol.get("発送", "327189638011"), "payment": pol.get("支払い", "318927569011"),
                       "returns": pol.get("返品", "318925133011")},
          "bestOffer": None,
          "pkg": {"weightG": w, "lengthCm": l, "widthCm": wd, "heightCm": h},
          "ledger": {"src": c["url"], "cost": c["price"], "ship": ship, "feeRate": list_fee(kind.get("手数料率", 0.1742)),
                     "dutyRate": kind.get("関税率", 0.15), "fixed": 0, "dom": c.get("dom", 2000), "fx": 152,
                     "note": "GitHubの判定（%s）" % kind["名前"]}}
    if cond >= 3000:
        cd = "Used. " + (" ".join(x.rstrip(".") + "." for x in nts) + " " if nts else "") + \
             (cn["func"] if cn["func"] else "NOT TESTED - we have not tested this item and its function is not confirmed.") + \
             (" Included: %s." % cn["box"] if cn.get("box") else "") + " Please judge from the photos."
        pl["conditionDescription"] = cd[:1000]
    # 値下げ交渉：common.best_offer_terms（教科書の式・フロアの値段で出すときは受けない）
    lg = pl["ledger"]
    pl["bestOffer"] = best_offer_terms({"為替": lg["fx"], "手数料率": lg["feeRate"], "関税率": lg["dutyRate"], "仕入値(円)": lg["cost"],
                                               "出品時の海外送料(円)": lg["ship"], "固定費(円)": lg["fixed"], "国内送料(円)": lg["dom"]},
                                              settings(), price, fp=fp)
    return pl


AD_NAME = "eBayツール 自動広告（上限5.1%）"


def promote_new(eb, rate):
    """GitHub で出した出品（台帳のメモ「GitHubの判定と出品」・出品中）に広告（プロモーテッド・売れたときだけ払う）を付ける。
    GAS と同じキャンペーン。広告率は 手数料率（17.42%）に入れてある広告の見込みの中。1件ずつ結果を見る"""
    p = os.path.join(ROOT, "data", "判定", "広告済み.json")
    done = load_json(p, {})
    ids = [r["eBayの出品ID"] for r in read_ledger() if r.get("offerId") and r.get("状態") == "出品中"   # GitHub が見ている出品すべて（広告の点検もGitHubで）
           and r.get("eBayの出品ID") and r["eBayの出品ID"] not in done]
    if not ids:
        return ""
    try:
        _, j = eb.call("GET", "/sell/marketing/v1/ad_campaign?limit=200")
        c = [x for x in j.get("campaigns", []) if x.get("campaignName") == AD_NAME and x.get("campaignStatus") != "ENDED"]
        if not c:
            return "広告：GASのキャンペーンが見つからない"
        cid = c[0]["campaignId"]
        ok, bad = 0, []
        for i in range(0, len(ids), 50):
            part = ids[i:i + 50]
            _, r = eb.call("POST", "/sell/marketing/v1/ad_campaign/%s/bulk_create_ads_by_listing_id" % cid,
                           {"requests": [{"listingId": x, "bidPercentage": "%.1f" % rate} for x in part]})
            for res in r.get("responses", []):
                lid = str(res.get("listingId", ""))
                if int(res.get("statusCode") or 0) < 300 or "already" in json.dumps(res.get("errors", ""), ensure_ascii=False).lower():
                    done[lid] = jst()
                    ok += 1
                else:
                    bad.append("%s %s" % (lid, json.dumps(res.get("errors", ""), ensure_ascii=False)[:150]))
        save_json(p, done)
        return "広告を付けた %d品%s" % (ok, ("／できなかった：" + " / ".join(bad[:3])) if bad else "")
    except EbayError as e:
        return "広告でエラー：" + err_text(e)[:200]


def next_sku(c, n):
    p = os.path.join(ROOT, "data", "判定", "SKUの番号.json")
    d = load_json(p, {"n": 0})
    d["n"] = int(d["n"]) + 1
    save_json(p, d)
    code = {"楽天": "RK", "Yahoo!": "YS", "イシバシ楽器": "IS", "カメラの八百富": "YT", "フジヤカメラ": "FJ", "トレファク": "TF", "ハードオフ": "HO", "メルカリ（人）": "MR", "Amazon（人）": "AZ", "Yahoo!フリマ": "YF", "ヤフオク": "YA", "ラクマ": "RM", "Amazon": "AZ", "メルカリ": "MC"}.get(c["src"], "ST")
    return "G%s-%06d" % (code, d["n"])


def withdraw_asked(eb, live):
    """オーナーに「出品をやめて」と言われた品（data/判定/取り下げ.json の SKU）を終える：withdraw → 読み直して UNPUBLISHED → 台帳を「終了」"""
    p = os.path.join(ROOT, "data", "判定", "取り下げ.json")
    d = load_json(p, {"待ち": [], "済み": []})
    if not d.get("待ち") or not live:
        return ""
    led = {r["SKU"]: r for r in read_ledger()}
    ok, bad, rows = [], [], []
    for sku in list(d["待ち"]):
        r = led.get(sku)
        if not r or not r.get("offerId"):
            bad.append((sku, "台帳に offerId が無い"))
            continue
        try:
            o = [x for x in eb.offers_of(sku) if x.get("offerId") == r["offerId"]]
            if o and o[0].get("status") == "PUBLISHED":
                eb.withdraw(r["offerId"])
            o = [x for x in eb.offers_of(sku) if x.get("offerId") == r["offerId"]]
            if o and o[0].get("status") != "UNPUBLISHED":
                raise RuntimeError("読み直しても UNPUBLISHED になっていない")
            rows.append({"SKU": sku, "状態": "終了", "メモ": (r.get("メモ", "") + "・%s オーナーの指示で出品をやめた" % jst())[:500]})
            ok.append(sku)
            d["待ち"].remove(sku)
            d["済み"].append({"SKU": sku, "時刻": jst()})
        except (EbayError, RuntimeError) as e:
            bad.append((sku, err_text(e)[:300]))
    if rows:
        save_ledger(rows, ["状態", "メモ"], NAME)
    save_json(p, d)
    return "出品をやめた：%s%s" % ("・".join(ok) or "なし", ("／できなかった：" + " / ".join("%s %s" % b for b in bad)) if bad else "")


def main():
    cfg, tt = settings(), timetable(NAME)
    tt_title.update(tt)
    t_bright_end = time.time() + 60 * float(tt.get("写真を明るくする時間_分", 12))   # 30分で切られないよう、補正は始めてから12分まで
    live = bool(tt.get("実行"))
    mark_started(NAME)
    eb = Ebay()
    if not eb.ready():
        write_run(NAME, False, 0, 1)
        print("eBay の鍵が無い")
        return 0
    wd_note = withdraw_asked(eb, live)
    if wd_note:
        print(wd_note)
        notify("【判定と出品】" + wd_note)
        wd_note = ""
    ls = listing_limit_stopped()
    left = listing_limit_left()
    cap_usd = float(tt.get("今出す売値の上限_ドル", 0) or 0)   # 今は出さない（後回し）線。11/20 7:46 オーナー「今は高額商品出品控えて」（0 なら上限なし）
    never_usd = float(tt.get("出さない売値の上限_ドル", 0) or 0)   # これを超える品は出さない（見送り）。11/20 7:44 オーナー「今後は1000以上の商品出品しないで」
    min_usd = float(tt.get("上限の残りで出す最低の売値_ドル", 60))
    # 11/21 18:47 オーナー「1 → 2 → 3」：今月の残りの枠が少ないときは、安めの品（$200 まで）を先に出す（同じ枠で多く出して実績を積む）
    if left is not None and left < float(tt.get("安めを先に出す残り_ドル", 3000)):
        cheap = float(tt.get("枠が少ないときの売値の上限_ドル", 200))
        if not cap_usd or cap_usd > cheap:
            cap_usd = cheap
            print("今月の残り $%.0f：$%.0f を超える品は後回し（安めを先に出す）" % (left, cheap))
    if ls and live and left is not None and left >= min_usd:
        print("eBay の出品の上限：今月の残り $%.2f に収まる品だけ出す（11/19 14:08 オーナー「出品枠額がなくなるまで出品して」）" % left)
        ls = None
    if ls and live:
        print("eBay の出品の上限に当たったので、%s まで出品しない（判定もしない）" % ls["再開してよい時刻"][:16])
        ad = promote_new(eb, float(tt.get("広告率", 2.0)))
        if ad:
            print(ad)
            notify("【判定と出品】" + ad)
        write_run(NAME, True, 0, 0)
        return 0
    if browse_stopped():
        write_run(NAME, True, 0, 0)
        print("検索の回数上限で止めている")
        return 0
    rem = eb.browse_remaining() or {}
    floor_left = int(tt.get("Browseの残りの下限", 1500))
    if rem.get("remaining") is not None and int(rem["remaining"]) < floor_left:
        print("Browse の残り %s 回（下限 %d）なので、今回は判定しない" % (rem["remaining"], floor_left))
        write_run(NAME, True, 0, 0)
        return 0
    kinds = load_json(os.path.join(ROOT, "data", "判定", "種類.json"), {})
    new_cat = load_json(os.path.join(ROOT, "data", "判定", "新しいカテゴリの出品.json"), {})
    cpd = load_json(os.path.join(ROOT, "data", "判定", "コストプラスの数.json"), {})
    cp_today = int(cpd.get(now().strftime("%Y-%m-%d"), 0))
    cp_cfg = (settings().get("値付けの式_第5章") or {})
    st = load_json(os.path.join(ROOT, "data", "判定", "送料表.json"), {})
    qs = {"floorYen": 1500, "floorRate": 0.05, "tol": 0.30, "high": 100, "overMax": 1.4}
    qs.update(cfg.get("判定", {}).get("値付け", {}))
    me = cfg.get("店", {}).get("セラー名", "").lower()
    led = read_ledger()
    my_ids = {r.get("eBayの出品ID") for r in led}
    ledger_skus = {r["SKU"] for r in led}
    live_models = [m for m in (mkey(model_of(r.get("タイトル"))) for r in led if r.get("状態") == "出品中" and r.get("タイトル")) if m]
    # 12/10 19:10：タイトルから型番を読めない出品中の品（Orient RN-AC0F07S・UL01YH20 など）があり、同じ型番を2品出していた（AIの見落とし）。
    # 型番がタイトルにそのまま入っているかでも見る
    _lb = ["|" + "|".join(re.sub(r"[^A-Z0-9]+", " ", str(r.get("タイトル") or "").upper().replace("-", "")) for r in led if r.get("状態") == "出品中") + "|"]

    def in_live(model):
        mm = re.sub(r"[^A-Z0-9]", "", str(model or "").upper())
        return len(mm) >= 4 and re.search(r"(?<![A-Z0-9])" + re.escape(mm) + r"(?![A-Z0-9])", _lb[0]) is not None
    done_p = os.path.join(ROOT, "data", "判定", "判定済み.json")
    done = {k: v for k, v in load_json(done_p, {}).items() if v.get("t", 0) >= now().timestamp() - 14 * 86400}
    back = load_json(os.path.join(ROOT, "data", "店の地引網", "送る待ち.json"), []) + \
        load_json(os.path.join(ROOT, "data", "店のサイトの地引網", "送る待ち.json"), []) + (gas_cands() if tt.get("GASにv667") and not no_gas() else []) + \
        load_json(os.path.join(ROOT, "data", "人の候補", "送る待ち.json"), []) + \
        load_json(os.path.join(ROOT, "data", "フリマ新着", "リスト外の候補.json"), []) + \
        load_json(os.path.join(ROOT, "data", "ラクマ", "送る待ち.json"), []) + \
        load_json(os.path.join(ROOT, "data", "メルカリ", "送る待ち.json"), []) + \
        load_json(os.path.join(ROOT, "data", "Amazon", "送る待ち.json"), [])   # 11/24 09:34 オーナー「Amazonも定期タスクで探して」：パソコンの定期タスクが集めた品   # 11/19 10:32 オーナー「1と使い回し3日」：型番リストに無いフリマの品   # メルカリ：人が集めた候補（教科書 第18章。プログラムはメルカリを開かない）
    # 12/12 09:28 オーナー「まとめて送るバー作って！仕入先から出品したい商品だすから、手動で押した商品は見送りにしないで利益が出る状態で出品して！
    # 自動リサーチ、自動出品の出品基準は既存のまま」：ブックマークバーのボタンで送った品（manual_intake が読んだ品・data/手動/送る待ち.json）
    back += [dict(c, _approved=True, 手動=True) for c in load_json(os.path.join(ROOT, "data", "手動", "送る待ち.json"), []) if c["id"] not in done]
    # メルカリ（メール・ブラウザで集めた品）は、オーナーがGOを出した品だけ出品する（11/18 21:45 オーナー「メルカリはこれをやって」）
    import glob as _glob
    mgo_p = os.path.join(ROOT, "data", "判定", "メルカリGO待ち.json")
    mgo = {k: v for k, v in load_json(mgo_p, {}).items() if v.get("t", 0) >= now().timestamp() - 7 * 86400}
    mauto_p = os.path.join(ROOT, "data", "判定", "メルカリの自動出品.json")
    mauto = load_json(mauto_p, {})
    # 11/21 21:34 オーナー「在庫管理もしっかりして！」：出品中のメルカリの品が、1日に見回れる数（時刻表 メルカリの見回り_1日）に届いたら、
    # メルカリの自動出品を止める（見回れない品を増やさない）。止めた品は今までどおり「GO確認待ち」。
    # 11/29 17:18 オーナー「1と3を進めて」：個人の1点物（メルカリ・Yahoo!フリマ・ヤフオク・ラクマ）の新しい出品は1日の上限まで
    ONEOFF = re.compile(r"mercari\.com/|paypayfleamarket\.yahoo\.co\.jp|auctions\.yahoo\.co\.jp|page\.auctions\.yahoo|fril\.jp|rakuma\.rakuten", re.I)
    oneoff_p = os.path.join(ROOT, "data", "判定", "1点物の出品.json")
    oneoff = load_json(oneoff_p, {})
    oneoff_cap = int(tt.get("1点物の出品_1日", 10 ** 6))
    m_live = sum(1 for r in led if r.get("状態") == "出品中" and "mercari.com/item/" in str(r.get("仕入元URL", "")))
    m_cap = int(tt.get("メルカリの見回り_1日", 180))
    # 12/10 18:53：1日の数は「本当に出した品」で数える（前は GO の判定・GO確認待ちの出し直しのたびに数えていて、出していないのに60に届いていた・AIのまちがい）
    _today = now().strftime("%Y-%m-%d")
    m_today = sum(1 for r in led if r.get("出品日") == _today and "mercari.com/item/" in str(r.get("仕入元URL", "")))
    m_run = [0]
    m_day_cap = min(int(tt.get("メルカリの自動出品_1日", 5)), m_today + max(0, m_cap - m_live))   # 空きの分だけ
    if m_live >= m_cap:
        print("メルカリ：出品中 %d 品が見回りの上限 %d に届いたので、自動出品を止める" % (m_live, m_cap))
    approved, ans_files = set(), []
    for f in sorted(_glob.glob(os.path.join(ROOT, "data", "答え", "*.json"))):
        a = load_json(f, {})
        if a.get("種類") == "メルカリGO":
            approved |= {str(x) for x in (a.get("商品") or [])}
            ans_files.append(f)
    for k, v in mgo.items():
        # 11/21 19:04 オーナー「…私のショップもやって」：GO確認待ちのうち、集めてから24時間以内の品も自動で出す（1日の上限の中）
        recent = v.get("t", 0) >= now().timestamp() - 86400 and m_today + m_run[0] < m_day_cap
        if v.get("商品") in approved or recent:
            if recent and v.get("商品") not in approved:
                m_run[0] += 1
            back.append(dict(v["候補"], _approved=True))
    # 同じ型番は一番安い1品。判定済み・出品中の型番は飛ばす
    from common import rested_models
    RESTED = rested_models()   # 12/10 12:37 オーナー「はい」：反応が悪い型番は休ませる
    best, pre = {}, collections.Counter()
    for c in sorted(back, key=lambda c: (not c.get("_approved"), c["price"])):
        k = mkey(c["型番"])
        if (c["id"] in done and not c.get("_approved")) or k in best or len(k) < 4 or not re.search(r"\d", k):
            continue
        # 11/19 9:11 オーナー「やって」：付属品・出品中の型番は、判定の枠（1回の上限）を使わずに先に外す（検索も使わない）
        if not c.get("_approved"):
            why = ""
            if judge.is_acc_ja(c["title"], c["型番"]):
                why = "付属品・部品（本体ではない）"
            elif any(same_model(k, m) for m in live_models) or in_live(c["型番"]):
                why = "同じ型番がもう出品中"
            elif k in RESTED:
                why = "休ませる型番（反応が悪い）"
            if why:
                done[c["id"]] = {"t": now().timestamp(), "結論": "見送り", "理由": why + "（先に外した）"}
                pre[why] += 1
                continue
        best[k] = c
    judge.comp_cache_load(os.path.join(ROOT, "data", "判定", "相場の写し.json"), tt.get("相場の使い回し_時間", 6), tt.get("相場の使い回し_競合なし_時間"))   # 11/19 10:32 オーナー「使い回し3日」   # 11/19 8:52 オーナー「おすすめは1から」
    # 11/28 07:49 オーナー「日本にしかない時計、カメラを中心に出品して！日本らしい商品!」：日本らしい品・時計・カメラを先に判定する
    SELLER_MODELS = {mkey(a.get("model")) for a in load_json(os.path.join(ROOT, "data", "型番リスト", "追加.json"), []) if "お手本セラー" in str(a.get("なぜ"))}

    from sold_first import sold_keys as _sk
    SOLD_MODELS = {mkey(x) for x in _sk()}

    def jp_score(c):
        t = c.get("title") or ""
        sc = 0
        if JP_ONLY.search(t) or JP_MODEL.search(c.get("型番") or ""):
            sc -= 2
        if re.search(r"腕時計|ウォッチ|watch|時計|カメラ|camera|レンズ|lens|フィルム|一眼|二眼|レンジファインダー", t, re.I):
            sc -= 1
        # 12/13 11:00 オーナー「はい」：見られている・売れているカメラ・レンズ・ビデオカメラを先に、腕時計は後ろに回す（出す・出さないの線は変えない）
        if re.search(r"カメラ|camera|レンズ|lens|フィルム|一眼|二眼|レンジファインダー|ビデオ|ハンディカム|handycam|camcorder|minidv|mini ?dv|hi8", t, re.I):
            sc -= 4
        elif re.search(r"腕時計|ウォッチ|watch|時計|g-?shock|ジーショック", t, re.I):
            sc += 4
        # 11/28 09:13 オーナー「今後この人の出品真似して！デジタルカメラ中心に出品して！動作確認済みの商品を多めに出品がベスト！」
        if DIGI.search(t) or mkey(c.get("型番") or "") in SELLER_MODELS:
            sc -= 4
        if WORKING.search(t + " " + str(c.get("desc") or "")):
            sc -= 2
        # 12/04 21:23 オーナー「明日これを中心に…直近30日に売れた商品！」：売れた型番をいちばん先に
        if mkey(c.get("型番") or "") in SOLD_MODELS:
            sc -= 10
        # 12/10 21:51 オーナー「今後フリマを多めに出品して、自動リサーチして！楽天市場、yahooショピング全然売らない」：
        # フリマ（メルカリ・ラクマ・Yahoo!フリマ・ヤフオク）を先に、楽天・Yahoo!ショッピングは後に判定する
        u = str(c.get("url") or "")
        if c.get("手動"):   # 12/12 09:28 手動で送った品をいちばん先に
            sc -= 100
        if re.search(r"mercari\.com|fril\.jp|paypayfleamarket|auctions\.yahoo", u):
            sc -= 8
        elif c.get("src") in ("楽天", "Yahoo!") or re.search(r"rakuten\.co\.jp|shopping\.yahoo", u):
            sc += 6
        return sc
    # 12/14 19:40 オーナー「今時計、エフェクター、カメラ、他の機械系の自動リサーチ止めて！」→「集めた候補も出さない」：
    # 時刻表 判定と出品 → 機械系の自動出品を止める が true の間は、手動で送った品だけ判定する（集めてある候補は残しておく）
    _pool = [c for c in best.values() if c.get("手動")] if tt.get("機械系の自動出品を止める") else list(best.values())
    todo = sorted(_pool, key=lambda c: (not c.get("_approved"), jp_score(c)))[: int(tt.get("1回に判定する上限_件", 40))]
    n_list = int(tt.get("1回の出品の上限_件", 20))
    if live and not tt.get("カナリア済み"):
        n_list = min(n_list, int(tt.get("カナリアの件数", 5)))
    loc = location_key(eb, cfg) if live else ""
    res, listed, rows, gas_items, errs = [], [], [], [], []
    for c in todo:
        k = mkey(c["型番"])
        r = {"id": c["id"], "url": c["url"], "型番": c["型番"], "仕入値": c["price"], "仕入元の商品名": c["title"][:80]}
        dup = None if c.get("手動") else (next((m for m in live_models if same_model(k, m)), None) or (c["型番"] if in_live(c["型番"]) else None))   # 12/15 08:57 オーナー「手動で出した商品は見送りにせず出品して」
        if dup:
            r.update(結論="見送り", 理由="同じ型番がもう出品中（%s）" % dup)
        elif bad_shop(c["url"]):
            r.update(結論="見送り", 理由="店の規約で使わない店（転売の購入を断る・転載の禁止）")
        elif not c.get("手動") and tt.get("カメラと時計を出さない") and CAM_WATCH.search(c.get("title") or ""):
            r.update(結論="見送り", 理由="カメラ・時計（12/15 08:42 オーナー「はい」：手動でもカメラ・時計は出さない）")
        elif not c.get("手動") and (judge.RULE_OUT.search(judge.plain(c["title"])) or judge.RULE_OUT.search(c["型番"])):
            r.update(結論="見送り", 理由="キャラクター・ゲーム・限定品（決めごとA）")
        elif not c.get("手動") and BIKE.search(c["title"] or "") or not c.get("手動") and (re.search(r"シマノ|shimano", c["title"] or "", re.I) and BIKE_MODEL.match(c["型番"] or "")):
            r.update(結論="見送り", 理由="自転車の部品（11/23 19:07・11/28 11:44 の決めごと。店に合わない）")
        elif not c.get("手動") and tt.get("大きい重い品を出さない", True) and (BIG_ALWAYS.search(c["title"] or "") or (HEAVY.search(c["title"] or "") and not LIGHT.search(c["title"] or ""))):
            r.update(結論="見送り", 理由="大きい・重い品（11/28 10:44 オーナー「デカ重そうな商品出品やめて」）")
        elif ip_bad(c["title"]):
            r.update(結論="見送り", 理由="規約のリスクの言葉（%s）" % ip_bad(c["title"]))
        elif not c.get("手動") and judge.is_acc_ja(c["title"], c["型番"]):
            r.update(結論="見送り", 理由="付属品・部品（本体ではない）")
        elif kind_of(c["url"], cfg) not in ("A", "B", "C") and c.get("src") not in NO_GAS:   # ラクマ＝GitHub のブラウザ、Amazon＝パソコンの定期タスクが在庫を見る（11/24 15:05）
            r.update(結論="GASへ", 理由="在庫の監視が見られない仕入元")
        else:
            cond = judge.cond_of(c["title"])
            if cond is None:   # 11/18 オーナー「GitHubで」：読めない品は中古として出す（実物より悪く書く側にそろえる）
                cond = 3000
            if True:
                cats = []
                try:
                    act = judge.comps(eb, c["型番"], cond, me, my_ids, cats)
                except EbayError as e:
                    if e.status == 429:
                        browse_stop(rem.get("reset") or "")
                        r.update(結論="エラー", 理由="検索の回数上限（429）")
                        res.append(r)
                        break
                    r.update(結論="エラー", 理由=err_text(e)[:300])
                    res.append(r)
                    continue
                cc = collections.Counter(cats).most_common(1)
                cat = cc[0][0] if cc and cc[0][1] * 2 >= len(cats) else ""
                # 11/24 19:23 オーナー「おすすめは 2でお願いします」：競合が無い品は、教科書 第5章のコストプラスで出す。
                # ただし型番が商品名にそのまま入っていて、ブランド名も商品名にある品だけ。1日の上限 時刻表 判定と出品 → コストプラス_1日。
                cp = False
                if len(act) < int(tt.get("競合の最低件数", 1)) and (c.get("手動") or cp_today < int(tt.get("コストプラス_1日", 5))):
                    mk = (c.get("メーカー") or "").strip()
                    if c.get("手動") or (title_make.check_model(c.get("型番", ""), c.get("title", ""), "") and mk and mk.lower() in c.get("title", "").lower()):
                        try:
                            _, sg = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_category_suggestions?q=" + urllib.parse.quote("%s %s" % (c.get("brand_en") or mk, c.get("型番", ""))))
                            sugg = [x["category"]["categoryId"] for x in (sg or {}).get("categorySuggestions") or []]
                        except EbayError:
                            sugg = []
                        cat = next((x for x in sugg if x in kinds), "")
                        cp = bool(cat)
                # 11/23 19:07 オーナー「1〜3やって」：①まちがったカテゴリの直し（ビデオカメラがアニメのグッズに出る など）③店に合わないカテゴリは見送り
                skip_cat = False
                fx = (tt.get("カテゴリの直し") or {}).get(cat)
                if fx:
                    if re.search(fx["型番の形"], "%s %s" % (c.get("型番", ""), c.get("name", "")), re.I):
                        cat = fx["先"]
                    else:
                        skip_cat = True
                if cat in set(tt.get("見送りのカテゴリ") or []):
                    skip_cat = True
                # 12/05：カメラ本体・ビデオカメラを「レンズ」（3323）のカテゴリで、レンズの競合と比べて出していた（13品・値段も高すぎ）。
                # 仕入れ先の商品名が本体なのに競合のカテゴリがレンズなら出さない
                _nm = "%s %s" % (c.get("name", ""), c.get("title", ""))
                if cat == "3323" and re.search(r"デジカメ|コンデジ|デジタルカメラ|ミラーレス|一眼レフ|ビデオカメラ|ハンディカム|ボディ|本体|Cyber-?shot|COOLPIX|IXY|PowerShot|EXILIM|FinePix|LUMIX|Handycam", _nm, re.I) \
                        and (re.search(r"キット|kit|ボディ|body|本体", _nm, re.I) or
                             not re.search(r"レンズ単体|交換レンズ|単焦点|ズームレンズ|\d+\s*-?\s*\d*\s*mm\s*F\s*\d", _nm, re.I)):
                    skip_cat = True
                kind = None if skip_cat else (kinds.get(cat) or auto_kind(cat, kinds))
                if c.get("手動") and not kind and not skip_cat:   # 手動の品：競合のカテゴリが決めてある種類でなければ、eBay のカテゴリの提案から選ぶ
                    try:
                        _, sg = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_category_suggestions?q=" + urllib.parse.quote("%s %s" % (c.get("メーカー", ""), c.get("型番", ""))))
                        cat2 = next((x["category"]["categoryId"] for x in (sg or {}).get("categorySuggestions") or [] if x["category"]["categoryId"] in kinds), "")
                    except EbayError:
                        cat2 = ""
                    if cat2:
                        cat, kind = cat2, kinds[cat2]
                r.update(競合の数=len(act), 競合=act[:5], カテゴリ=cat)
                if len(act) < int(tt.get("競合の最低件数", 1)) and not cp:   # 11/20 9:41 オーナー「A→Bでお願い」：競合1件でも、その値段とフロアで値付けする（前は2件未満を GAS へ）
                    r.update(結論="見送り", 理由="eBayに同じ型番の競合が無い（相場と比べられない）")
                elif not cp and not c.get("手動") and c["price"] > float(qs.get("相場の中央値に対する仕入値の上限", 0.6)) * statistics.median(act) * 152:
                    r.update(結論="見送り", 理由="仕入値が相場の中央値の%d割を超える（教科書 第21章）" % round(float(qs.get("相場の中央値に対する仕入値の上限", 0.6)) * 10))
                elif not cp and not c.get("手動") and c["price"] < 0.2 * act[0] * 152:
                    r.update(結論="見送り", 理由="仕入値がeBayの最安の2割未満（付属品・別物の疑い）")
                elif skip_cat:
                    r.update(結論="見送り", 理由="店に合わないカテゴリ（%s %s）" % (cat, judge.CAT_NAMES.get(cat, "")))
                elif not kind:
                    r.update(結論="GASへ", 理由="決めてある種類のカテゴリではない（%s）" % (cat or "多数決できない"))
                elif kind.get("新しい") and new_cat.get(cat, 0) >= int(tt.get("新しいカテゴリのカナリア_件", 2)):
                    r.update(結論="GO（後回し）", 理由="新しいカテゴリのカナリア（%s）はオーナーが見てから" % kind["名前"])
                else:
                    _w, _bx, _acc = judge.acc_pack(kind["重さ_g"], kind["箱"], c["title"] + " " + str(c.get("説明") or ""))   # 11/30 07:19 オーナー「付属品を送料込みで」
                    ship = judge.ship_fedex(_w, _bx, st["FedEx"])
                    d = {"cost": c["price"], "dom": c.get("dom", 2000), "ship": ship, "fee": list_fee(kind.get("手数料率", 0.1742)),
                         "duty": kind.get("関税率", 0.15), "fixed": 0, "fx": cur_fx()}   # 12/13 15:58：為替は店の設定（毎日読む値）から
                    price, how, fp = judge.cost_plus(d, qs, cp_cfg) if cp else judge.quote(act, d, qs)
                    if c.get("手動") and price is None and fp:   # 手動の品：順位の線で出せなくても、利益の下限の値段（フロア）で出す
                        price, how = math.ceil(fp * 100 - 1e-6) / 100, "手動：利益の下限の値段（%s）" % how
                    _op = None
                    try:   # 12/19 20:54 オーナー「相場と会わない場合は私が金額をきめる…赤字のばあいは見送り」
                        _oy = float(c.get("オーナーの値段_円") or 0) if c.get("手動") else 0
                        _op = round(_oy / cur_fx(), 2) if _oy > 0 else None
                    except Exception:
                        _op = None
                    if _op:
                        price, how = _op, "オーナーの金額 $%.2f" % _op
                    # 12/13 15:58（zaiko の指示書）：利益率の上限より高くしない・$xx.99 にそろえる（店の設定で入れたときだけ）
                    _cr = (settings().get("値付けの式_第5章", {}) or {}).get("利益率の上限")
                    if price is not None and not _op:
                        _cap = None
                        if _cr:
                            lo, hi = (fp or 1.0), max(price, (fp or 1.0)) * 3
                            for _ in range(40):
                                mid = (lo + hi) / 2
                                if judge.profit(mid, d)[1] > _cr:
                                    hi = mid
                                else:
                                    lo = mid
                            _cap = round(lo, 2) if judge.profit(lo, d)[1] <= _cr + 1e-6 else None
                        _p0 = price
                        price = tidy_price(price, fp, _cap)
                        if price != _p0:
                            how = "%s → $%.2f（%s）" % (how, price, "利益率の上限・.99" if _cap and _p0 > (_cap or 1e9) else ".99 にそろえる")
                    if cp and price is not None and not c.get("手動"):
                        cp_today += 1
                        cpd[now().strftime("%Y-%m-%d")] = cp_today
                        save_json(os.path.join(ROOT, "data", "判定", "コストプラスの数.json"), cpd)
                    r.update(種類=kind["名前"], 送料=ship, 国内送料=d["dom"], フロア=fp, 値段の決め方=how)
                    if price is None:
                        r.update(結論="見送り", 理由=how)
                    else:
                        py, pr = judge.profit(price, d)
                        r.update(値段=price, 利益=py, 利益率=round(pr, 4))
                        if _op and py < 0:
                            r.update(結論="見送り", 理由="オーナーの金額 $%.2f では赤字（%s円）" % (_op, format(int(py), ",")))
                        elif not _op and (py < qs["floorYen"] or pr < qs["floorRate"] - 1e-9):
                            r.update(結論="見送り", 理由="利益の条件を満たさない")
                        elif c.get("写真ファイル") and len(c["写真ファイル"]) < int(tt.get("写真の最低枚数", 3)):
                            r.update(結論="人に返す", 理由="送られた写真が%d枚未満" % int(tt.get("写真の最低枚数", 3)))
                        elif not c.get("写真ファイル") and len(c.setdefault("_photos", more_photos(c))) < int(tt.get("写真の最低枚数", 3)):
                            r.update(結論="GASへ", 理由="写真が%d枚未満（GASが商品ページから集める）" % int(tt.get("写真の最低枚数", 3)))
                        elif ONEOFF.search(str(c.get("url") or "")) and oneoff.get(now().strftime("%Y-%m-%d"), 0) >= oneoff_cap:
                            # 11/29 17:18 オーナー「1と3を進めて」：基準以下の間は、在庫切れが起きやすい個人の1点物の新しい出品を減らす（時刻表 判定と出品 → 1点物の出品_1日）
                            r.update(結論="GO（後回し）", 理由="個人の1点物は1日%d品まで（基準以下の間・在庫切れの不良を出さない）" % oneoff_cap)
                        else:
                            r.update(結論="GO")
                            live_models.append(k)
                            _lb[0] += re.sub(r"[^A-Z0-9]", "", str(c["型番"]).upper()) + "|"
                            if ONEOFF.search(str(c.get("url") or "")):
                                oneoff[now().strftime("%Y-%m-%d")] = oneoff.get(now().strftime("%Y-%m-%d"), 0) + 1
                                save_json(oneoff_p, {k2: v2 for k2, v2 in oneoff.items() if k2 >= (now() - dt.timedelta(days=14)).strftime("%Y-%m-%d")})
                            if kind.get("新しい"):
                                new_cat[cat] = new_cat.get(cat, 0) + 1
                                save_json(os.path.join(ROOT, "data", "判定", "新しいカテゴリの出品.json"), new_cat)
                            mid = (re.search(r"mercari\.com/item/(m\d+)", c["url"]) or [None, ""])[1]
                            # 11/21 19:04 オーナー「…私のショップもやって！規約は承知済み」：メルカリも自動で出す（1日の上限 時刻表 メルカリの自動出品_1日）。
                            # 上限を超えた品だけ、今までどおり「GO確認待ち」
                            mday = now().strftime("%Y-%m-%d")
                            if mid and not str(c["id"]).startswith("人:") and not c.get("_approved") and \
                                    m_today + m_run[0] < m_day_cap:
                                c["_approved"] = True
                                m_run[0] += 1
                                mauto[mday] = mauto.get(mday, 0) + 1
                            if mid and not str(c["id"]).startswith("人:") and not c.get("_approved"):
                                r.update(結論="GO確認待ち", 理由="メルカリはオーナーのGOで出品")
                                mgo[c["id"]] = {"t": now().timestamp(), "商品": mid, "型番": c["型番"], "仕入値": c["price"], "値段": price, "利益": py, "url": c["url"],
                                                "候補": {kk: vv for kk, vv in c.items() if not kk.startswith("_")}}
                            if live and len(listed) < n_list and (not listing_limit_stopped() or (listing_limit_left() or 0) >= min_usd) and c.get("写真ファイル") and not c.get("_photos"):
                                try:
                                    c["_photos"] = [eb.upload_image(os.path.join(ROOT, f)) for f in c["写真ファイル"][:24]]
                                except Exception as e:
                                    r.update(結論="エラー", 理由="写真を eBay に上げられない：" + err_text(e)[:300] if isinstance(e, EbayError) else str(e)[:300])
                            if r["結論"] == "GO" and live and never_usd and price > never_usd and not c.get("手動"):
                                r.update(結論="見送り", 理由="売値 $%.2f が出す上限 $%.0f を超える（11/20 7:44 オーナー「今後は1000以上の商品出品しないで」）" % (price, never_usd))
                            # 11/28 07:49 オーナー「アメリカで商品がたくさん回ってて、価格競争になりそうな商品はできる限り出品は後回しにして！」
                            _loc = judge.COMP_LOC.get(judge.norm(c["型番"]), {})
                            # 11/28 09:34 オーナー「アメリカで回っている品もどんどん出品して！戦略は日本」：時刻表 競合が多い品を後回し false で止める
                            if r["結論"] == "GO" and tt.get("競合が多い品を後回し", True) and not c.get("_approved") and not (JP_ONLY.search(c.get("title") or "") or JP_MODEL.search(c.get("型番") or "")) and \
                                    (_loc.get("数", 0) >= int(tt.get("競合が多い_件", 15)) or _loc.get("米国", 0) >= int(tt.get("米国の競合が多い_件", 3))):
                                r.update(結論="GO（後回し）", 理由="価格競争になりやすい（同じ型番の競合 %d件・うち米国から %d件）" % (_loc.get("数", 0), _loc.get("米国", 0)))
                            if r["結論"] == "GO" and live and not c.get("手動") and (cap_usd and price > cap_usd or (listing_limit_left() is not None and price > listing_limit_left())):
                                r.update(結論="GO（後回し）", 理由="今は出さない：%s" % ("高額（$%.0f 超え・11/20 7:46 オーナー「今は高額商品出品控えて」）" % cap_usd if cap_usd and price > cap_usd else "今月の出品の上限の残り $%.2f を超える" % listing_limit_left()))
                            if r["結論"] == "GO" and live and len(listed) < n_list and (not listing_limit_stopped() or (listing_limit_left() or 0) >= price):
                                sku = next_sku(c, 0)
                                # 11/22 11:13 オーナー「教科書に合わせて」：出品前に全部の写真の明るさを補正して eBay に上げる（失敗したら元の写真のまま）
                                if tt.get("写真を明るく") and time.time() < t_bright_end:
                                    try:
                                        import photo_bright
                                        b = photo_bright.brighten_all(c.get("_photos") or photos_of(c), eb, sku, tt.get("写真の補正") or {})
                                        if b:
                                            c["_photos"] = b
                                    except Exception:
                                        pass
                                try:
                                    pl = make_payload(c, kind, cat, cond, price, fp, ship, sku)
                                    item, offer, why = build(pl, loc)
                                except RuntimeError as e:
                                    item, why = None, str(e)
                                if not item:
                                    r.update(結論="エラー", 理由="出品データが足りない：" + why)
                                else:
                                    try:
                                        lid, oid = list_one(eb, pl, item, offer)
                                        r.update(出品="eBay %s" % lid, SKU=sku)
                                        listed.append((sku, lid, pl["title"], price))
                                        if listing_limit_left() is not None:
                                            listing_limit_spend(price)
                                        if c.get("src") not in NO_GAS:   # 11/24 09:45 オーナー「絶対Amazon，楽天ラクマ全ての工程GAS使わないで」
                                          gas_items.append({"itemId": lid, "offerId": oid, "sku": sku, "title": pl["title"], "price": price,
                                                          "cost": c["price"], "src": c["url"]})
                                        if sku not in ledger_skus:
                                            rows.append({"SKU": sku, "eBayの出品ID": lid, "offerId": oid, "仕入元URL": c["url"],
                                                         "仕入元の種類": kind_of(c["url"], cfg), "仕入値(円)": c["price"], "出品時の海外送料(円)": c.get("_ship", ship),
                                                         "売値(ドル)": "%.2f" % price, "状態": "出品中", "出品日": now().strftime("%Y-%m-%d"),
                                                         "タイトル": pl["title"], "eBayの状態ID": cond, "手数料率": d["fee"], "関税率": d["duty"],
                                                         "固定費(円)": 0, "国内送料(円)": d["dom"], "為替": 152, "移した日時": "",
                                                         "最後に値段を変えた日時": "", "メモ": "GitHubの判定と出品（%s・%s）" % (kind["名前"], how)})
                                    except (EbayError, RuntimeError, KeyError) as e:
                                        et = err_text(e)
                                        r.update(結論="エラー", 理由=et[:500], SKU=sku)
                                        errs.append((sku, et))
                                        if is_limit_error(et):   # 月の上限：残りの金額を記録。残りが最低の売値より少なければ、この回はもう出さない
                                            listing_limit_stop(et)
                                            r["結論"] = "GO（後回し）"
                                            if (listing_limit_left() or 0) < min_usd:
                                                n_list = 0
        r["t"] = now().timestamp()
        res.append(r)
        if str(c.get("id", "")).startswith("人:") and r["結論"] == "GASへ":
            r["結論"] = "人に返す"
        if live and r["結論"] == "GO確認待ち":
            done[c["id"]] = {"t": now().timestamp(), "結論": "GO確認待ち"}
        if live and c.get("_approved") and (r.get("出品") or r["結論"] not in ("GO", "GO（後回し）", "エラー")):
            mgo.pop(c["id"], None)
        if live and r["結論"] == "エラー" and re.search(r"already have on eBay|item specific .* is missing|duplicate", str(r.get("理由", "")), re.I):
            r["結論"] = "見送り"   # eBay が重複・必須の項目で止めた品は、毎時やり直さない（同じエラーで枠を使わない）
        # 12/14 10:27 オーナー「１」：出品の直前に出せないと決まった品（ジャンク・動作未確認・付属品の送料で下限に届かない・色が分からないなど）は、
        # 1回で「見送り」にして毎回の判定し直しをやめる（14日たつと判定済みから外れて、もう一度判定する）。通信・写真・回数上限のエラーは今までどおりやり直す
        if live and r["結論"] == "エラー" and str(r.get("理由", "")).startswith("出品データが足りない："):
            r["結論"] = "見送り"
        if live and r["結論"] in ("GO", "見送り", "人に返す") and (r["結論"] != "GO" or r.get("出品")):   # 影の運転の間は記録しない（GAS に今までどおり送る）
            done[c["id"]] = {"t": r["t"], "結論": r["結論"]}
        time.sleep(0.5)
    if rows:
        save_ledger(rows, list(rows[0].keys()), NAME)
    # 11/24 09:45 オーナー「絶対Amazon，楽天ラクマ全ての工程GAS使わないで！」：この2つの品は GAS へ回さず「見送り」にする
    no_gas_ids = {c["id"] for c in todo if c.get("src") in NO_GAS or no_gas()}   # 12/10 21:42 オーナー「GASは使わないで！」：どの品も GAS へ回さない
    for r in res:
        if r.get("id") in no_gas_ids and r.get("結論") == "GASへ":
            r["結論"], r["理由"] = "見送り", "GitHub で出せない（GASは使わない）／" + str(r.get("理由") or "")
            done[r["id"]] = {"t": now().timestamp(), "結論": "見送り"}
    # 店のサイトの地引網の品で「GASへ」になったものは、ここから GAS に送る（店の地引網の品は、店の地引網が送る）
    to_gas = [c for c in todo if c.get("src") not in ("楽天", "Yahoo!", "ラクマ", "Amazon", "メルカリ") and not str(c.get("id", "")).startswith("人:") and any(r.get("id") == c["id"] and r["結論"] == "GASへ" for r in res)]
    if live and to_gas:
        try:
            from flea_sweep import gas_post
            for src in sorted({c["src"] for c in to_gas}):
                part = [c for c in to_gas if c["src"] == src]
                for i in range(0, len(part), 15):
                    gas_post({"kind": "search", "perItem": True, "noAi": True, "keyword": "", "url": part[0]["url"].split("/")[0] + "//" + part[0]["url"].split("/")[2] + "/",
                              "site": src + "（GitHubの地引網）", "items": [{"url": c["url"], "title": c["title"][:200], "price": c["price"], "sold": False,
                                                                       "thumb": "\n".join(c.get("photos") or []), "model": c["型番"], "maker": c["メーカー"]} for c in part[i:i + 15]]})
                    time.sleep(3)
            for c in to_gas:
                done[c["id"]] = {"t": now().timestamp(), "結論": "GASへ送った"}
        except Exception as e:
            print("GASへ送れなかった：", str(e)[:200])
    gas_note = ""
    if gas_items and tt.get("GASにv664") and not no_gas():
        try:
            from flea_sweep import gas_post
            gas_note = gas_post({"kind": "ghnew", "items": gas_items})[:200]
        except Exception as e:
            gas_note = "GASへの知らせに失敗：" + str(e)[:200]
    for x in res:   # 手動の品は、出せなかったとき（エラー）も1回で終える（毎回判定し直さない・結果は Discord で知らせる）
        if str(x.get("id", "")).startswith("手:") and x["id"] not in done:
            done[x["id"]] = {"t": now().timestamp(), "結論": x.get("結論"), "理由": x.get("理由", "")}
    save_json(done_p, done)
    save_json(mgo_p, mgo)
    save_json(mauto_p, mauto)
    ch, cm = judge.comp_cache_save()
    if live and ans_files:   # 取り込んだ GO の答え（出品できた・できなかったに関わらず）は取り込み済みへ
        import shutil as _sh
        os.makedirs(os.path.join(ROOT, "data", "答え", "取り込み済み"), exist_ok=True)
        for f in ans_files:
            _sh.move(f, os.path.join(ROOT, "data", "答え", "取り込み済み", os.path.basename(f)))
    save_json(os.path.join(ROOT, "data", "判定", "記録", now().strftime("%Y%m%d_%H%M%S") + ".json"),
              {"時刻": jst(), "本番": live, "Browseの残り": rem.get("remaining"), "結果": res})
    cnt = collections.Counter(x["結論"] for x in res)
    msg = ["【判定と出品】%s %s：%d品を判定（GitHubだけ）" % (jst(), "本番" if live else "影の運転", len(res)),
           "・".join("%s %d" % kv for kv in cnt.most_common())]
    msg.append("相場の使い回し：%d回・eBayの検索 %d回" % (ch, cm))
    if pre:
        msg.append("判定の前に外した：" + "・".join("%s %d" % kv for kv in pre.most_common()))
    why = collections.Counter(x.get("理由", "") for x in res if x["結論"] in ("見送り", "GASへ"))
    if why:
        msg.append("理由：" + "・".join("%s %d" % (k[:30], v) for k, v in why.most_common(5)))
    hum = [x for x in res if str(x.get("id", "")).startswith("人:")]
    if hum:
        msg.append("メルカリ・Amazon（あなたが送った品）：" + " / ".join("%s %s%s" % (x["型番"], x["結論"], "（%s）" % x.get("理由", "")[:40] if x.get("理由") else "") for x in hum[:10]))
    man = [x for x in res if str(x.get("id", "")).startswith("手:")]
    if man:
        msg.append("【手動で送った品】\n" + "\n".join("・%s %s：%s%s" % (x["型番"], x["結論"], ("$%.2f 利益 %s円" % (x["値段"], format(int(x.get("利益") or 0), ","))) if x.get("値段") and x["結論"] == "GO" else "",
                                                          "（%s）" % x.get("理由", "")[:60] if x.get("理由") else "") for x in man[:15]))
    new_wait = [x for x in res if x.get("結論") == "GO確認待ち"]
    if new_wait:
        msg.append("【メルカリのGO確認】まだ売っているか確かめて、出すなら「メルカリGO 番号」と Claude に（番号は m から始まる商品番号）：\n" + "\n".join(
            "・%s %s 仕入 %s円 → $%.2f 利益 %s円 %s" % (mgo[c["id"]]["商品"], x["型番"], format(int(x["仕入値"]), ","), x.get("値段") or 0, format(int(x.get("利益") or 0), ","), x["url"])
            for x in new_wait for c in [next(cc for cc in todo if cc["id"] == x["id"])]))
    if listed:
        msg.append("出品した %d品：" % len(listed) + "・".join("%s $%.2f" % (t[:40], p) for _, _, t, p in listed[:10]))
        if not tt.get("カナリア済み"):
            msg.append("カナリア：公開ページを目で見てから カナリア済み を true に")
    if errs:
        msg.append("エラー：" + " / ".join("%s %s" % (s, e[:120]) for s, e in errs[:5]))
    if wd_note:
        msg.append(wd_note)
    if live and tt.get("広告率", 2.0):
        ad = promote_new(eb, float(tt.get("広告率", 2.0)))
        if ad:
            msg.append(ad)
    if gas_note.startswith("GASへの知らせに失敗"):
        msg.append(gas_note)
    if gas_items and not tt.get("GASにv664"):
        msg.append("GASの出品一覧にはまだ載せていない（v664を貼ったら GASにv664 を true に）")
    print("\n".join(msg))
    notify("\n".join(msg))
    write_run(NAME, not errs, len(listed), len(errs))
    return 0

_COMP_ASP = {}


def _comp_aspect(brand, model, cat, name):
    """同じ型番の競合（最大4品）の項目 name の値。2品以上・3分の2以上が同じ値のときだけ返す（12/14 09:49 ガラケー）。"""
    import collections, urllib.parse
    from common import Ebay as _Eb
    import comp_fill
    key = (brand, model, str(cat))
    if key not in _COMP_ASP:
        eb = _Eb()
        vals = []
        try:
            me = (settings().get("セラー名") or "ihdj_81").lower()
        except Exception:
            me = "ihdj_81"
        for it in comp_fill.comps(eb, brand, model, cat, me, set()):
            try:
                _, j = eb.call("GET", "/buy/browse/v1/item/" + urllib.parse.quote(it["itemId"]), kind="app",
                               headers={"X-EBAY-C-MARKETPLACE-ID": "EBAY_US"})
                vals.append({a["name"]: a["value"] for a in (j.get("localizedAspects") or [])})
            except Exception:
                continue
        _COMP_ASP[key] = vals
    vs = [d.get(name) for d in _COMP_ASP[key] if d.get(name) and not re.match(r"(?i)does not apply|n/?a|unknown", d.get(name))]
    if not vs:
        return None
    v, n = collections.Counter(vs).most_common(1)[0]
    return v if n >= 2 and n * 3 >= len(vs) * 2 else None


if __name__ == "__main__":
    sys.exit(main())
