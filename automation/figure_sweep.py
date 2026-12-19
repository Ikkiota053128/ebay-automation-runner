"""フィギュアの地引網（メルカリ・GitHub の中のブラウザ）。12/14 18:22 オーナー「はい」（18:10「アニメ系も入れる」→ 種類はフィギュア・上限なし）。
- 検索語は data/フィギュア/検索語.json（オーナーが足せる）。1回 時刻表 フィギュアの地引網 → 1回の検索語_件 ずつ順に、販売中だけを検索。
- 一覧の品から、3,000円以上・決まりに当たらない品（非公式・海賊版・コピー・同人・手作り・成人向け・ジャンク・破損・まとめ売り）を選び、
  商品ページを開いて写真（この品の写真だけ・3枚以上）・販売中・円の値段・説明を確かめて data/フィギュア/候補.json に入れる。
- 判定（英語の名前・同じ品の競合・値段）は figure_judge.py。ページの間の待ち時間・ロボットの確認でやめるのはメルカリの地引網と同じ。"""
import os, random, re, sys, time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from page_desc import item_desc
from common import ROOT, jst, load_json, save_json, timetable, notify, settings

FX = float((settings().get("値付けの式_第5章") or {}).get("為替_円per米ドル") or 150)
# 12/14 21:48 オーナー「フィギュアもいいけど、小さくて軽いアニメ系も自動リサーチして」：KIND=goods でアニメの小さいグッズを探す
KIND = os.environ.get("KIND") or "figure"
GOODS = KIND != "figure"   # 12/14 21:48 グッズ・12/15 06:51 オーナー「これらも全てリサーチに入れて」：ゲーム・トレカも
NAME = {"goods": "アニメグッズ", "game": "ゲーム", "card": "トレカ", "apparel": "アパレル", "toy": "おもちゃと本"}.get(KIND, "フィギュア")
tt = timetable(NAME + "の地引網") or {}
if tt.get("実行") is False:
    print("止めている"); sys.exit(0)
D = os.path.join(ROOT, "data", NAME)
# 12/17 14:54 オーナー「フィギュアの地引網を、もっと頻繁に回す　ここもっとふやして！」：言葉を SHARD（例 1/3）で分け、別のマシンで同時に回す。
# 2本目からは自分の状態・候補のファイル（状態_2.json・候補_2.json …）に書く（同じファイルを同時に書かない）。判定は候補*.json を全部読む。
SHARD_I, SHARD_N = [int(x) for x in (os.environ.get("SHARD") or "0/1").split("/")]
SUF = "" if SHARD_I == 0 else "_%d" % (SHARD_I + 1)
SP, QP = os.path.join(D, "状態%s.json" % SUF), os.path.join(D, "候補%s.json" % SUF)
WORDS = load_json(os.path.join(D, "検索語.json"), [])
# 出さない品（eBay の決まり：偽物・非公式品は出品禁止、成人向けは制限。返品の元になるジャンク・破損・まとめ売り）
NG = re.compile(r"非公式|互換|海外版|海外製|中国製|ノーブランド|模造|コピー|レプリカ|リペイント|改造|カスタム|ガレージキット|ガレキ|同人|手作り|ハンドメイド|"
                r"自作|R-?18|18禁|成人向|アダルト|キャストオフ|エロ|ジャンク|破損|欠品|欠損|折れ|難あり|訳あり|まとめ売り|まとめ|セット売り|詰め合わせ|"
                r"\d+体セット|\d+点セット|\d+種セット|\d+種類|セット|大量|空箱|箱のみ|台座のみ|パーツのみ|部品|本体なし|本体無し|本体は付属|本体別売|交換用|布製|ケースのみ", re.I)
# グッズ：大きい品（特大・抱き枕・クッション・タペストリーなど）・カード・フィギュア・服・本・ゲームは外す
BIGG = re.compile(r"特大|BIG|ビッグ|ジャンボ|等身大|抱き枕|クッション|タペストリー|ポスター|ブランケット|毛布|のぼり|"
                  r"フィギュア|ねんどろいど|figma|プライズ|カード|トレカ|ポケカ|ウエハース|シール|ステッカー|CD|DVD|Blu-?ray|ゲーム|ソフト|"
                  r"Tシャツ|パーカー|バッグ|リュック|漫画|コミック|画集|雑誌", re.I)
# ゲーム：据え置きの本体（大きい・重い）は外す。携帯機の本体・ソフト・周辺機器は探す。カードは外す
GAMEBAD = re.compile(r"(PS5|PS4|PS3|PS2|プレステ|プレイステーション\s*[2-5]|Xbox|セガサターン|メガドライブ|ドリームキャスト|ゲームキューブ|Wii\s*U?|スーパーファミコン|ファミコン|NINTENDO\s*64|ニンテンドウ64)\s*本体|"
                     r"本体.{0,6}(PS5|PS4|PS3|Xbox)|アーケード|筐体|モニター|テレビ|カード|トレカ|攻略本|設定資料|サントラ|ジャンク", re.I)
# トレカ：ポケモンカードは別の店（Japan Card Treasure7）とぶつかるので外す。オリパ・ストレージ・まとめは外す
CARDBAD = re.compile(r"ポケモン|ポケカ|pokemon|オリパ|オリジナルパック|ストレージ|まとめ|引退|大量|スリーブのみ|ローダー|プレイマット|デッキケース|サプライ|"
                     r"未開封BOX|BOX|カートン|パック", re.I)


# アパレル（12/15 07:01 オーナー「今後は、アパレルとアニメを中心に出品！」）：スニーカー・靴・高級ブランドは入れない（本物の確かめ・返品の危険）
APPBAD = re.compile(r"スニーカー|シューズ|靴|ブーツ|サンダル|ローファー|パンプス|ヴィトン|LOUIS ?VUITTON|シャネル|CHANEL|エルメス|HERMES|グッチ|GUCCI|プラダ|PRADA|"
                    r"ディオール|DIOR|バレンシアガ|BALENCIAGA|セリーヌ|CELINE|サンローラン|フェンディ|FENDI|ボッテガ|ロエベ|LOEWE|モンクレール|MONCLER|カナダグース|"
                    r"ノースフェイス|NORTH ?FACE|シュプリーム|SUPREME|ナイキ|NIKE|アディダス|ADIDAS|ジョーダン|JORDAN|ニューバランス|"
                    r"下着|ショーツ|ブラ|水着|靴下|ソックス|マスク|子供服|ベビー|キッズ|着物|浴衣|振袖|ダウン|毛皮|ファー|レザージャケット|革ジャン|ライダース", re.I)


def kind_bad(t):
    if KIND == "apparel":
        return APPBAD.search(t) or re.search(r"時計|ウォッチ|watch", t, re.I)
    if KIND == "goods":
        return BIGG.search(t)
    if KIND == "game":
        return GAMEBAD.search(t)
    if KIND == "card":
        return CARDBAD.search(t)
    if KIND == "toy":   # 12/17 12:11：おもちゃと本。中身のないもの・大きい品・まとめ売りは外す
        return re.search(r"箱のみ|空箱|説明書のみ|パーツのみ|部品のみ|ジャンク|大量|まとめ売り|ドールハウス|等身大|ポスター", t)
    return None


st = load_json(SP, {"i": 0, "見た": {}})
n = int(tt.get("1回の検索語_件", 8))
gap = tt.get("品の間_秒", [10, 16])
# 12/17 14:54 速さを前の回の結果で変える（止められなければ0.85倍・最短 品の間の最短_秒、止められたら1.5倍・最長 [30,50]）。12/10 20:27 のメルカリの地引網と同じ
_SPP = os.path.join(D, "速さ%s.json" % SUF)
_sp = load_json(_SPP, {}) or {}
if _sp.get("品の間_秒"):
    gap = _sp["品の間_秒"]
pick_max = int(tt.get("1回に選ぶ上限_件", 20))
low = int(tt.get("仕入れの下限_円", 3000))
T_END = time.time() + 60 * float(tt.get("時間の上限_分", 22))
i0 = int(st.get("i", 0)) % max(1, len(WORDS))
todo = (WORDS[i0:] + WORDS[:i0])[:n]
st["i"] = (i0 + n) % max(1, len(WORDS))
# 12/15 17:56 オーナー「売れた型番を読んで」（Terapeak のスクショ）：売れた品の検索語（data/<種類>/売れた検索語.json）を、期限まで毎回いちばん先に半分まで探す（順番に回す）
import datetime as _dt
_pri = load_json(os.path.join(D, "売れた検索語.json"), {}) or {}
_pw = [w for w in (_pri.get("語") or []) if w not in todo]
if _pw and (_pri.get("期限") or "9999") >= _dt.datetime.now().strftime("%Y-%m-%d %H:%M"):
    k = max(1, n // 2)
    p0 = int(st.get("pi", 0)) % len(_pw)
    head = (_pw[p0:] + _pw[:p0])[:k]
    st["pi"] = (p0 + k) % len(_pw)
    todo = head + [w for w in todo if w not in head][: max(0, n - len(head))]
# 12/17 11:27 オーナー「今日からテラピーク30日で2個以上売れた商品をおくるから、売れる型番、商品名で自動リサーチして！関係ないものは自動リサーチしないで！
# 勝手に推測して、売れそうな型番自動リサーチ禁止！」：探すのはオーナーが送った売れた品の言葉（売れた検索語.json・期限の中）だけ。ふだんの検索語.json は使わない
if tt.get("売れた語だけ", True):
    # 12/17 13:53 オーナー「ダメな型番はやすませるようにして！」：休ませた言葉（休ませる言葉.json）は探さない
    _rest = set(((load_json(os.path.join(D, "休ませる言葉.json"), {}) or {}).get("休み") or {}).keys())
    _all = [w for w in (_pri.get("語") or []) if w not in _rest] if (_pri.get("期限") or "9999") >= _dt.datetime.now().strftime("%Y-%m-%d %H:%M") else []
    # 12/18 23:05 オーナー「はい」：Terapeak の売れた数（売れた数.json）が多い言葉ほど回ってくる回数を増やす（5個以上は2回、10個以上は3回）
    _cnt = {k: int((v or {}).get("個") or 0) for k, v in ((load_json(os.path.join(D, "売れた数.json"), {}) or {}).get("語") or {}).items()}
    _all = sorted(_all, key=lambda w: -_cnt.get(w, 0))
    _all = _all + [w for w in _all if _cnt.get(w, 0) >= 5] + [w for w in _all if _cnt.get(w, 0) >= 10]
    # 12/18 21:37 オーナー「2」：売れた語から作った語（売れた語から作った語.json）も売れた語と一緒に探す
    _all += [w for w in ((load_json(os.path.join(D, "売れた語から作った語.json"), {}) or {}).get("語") or []) if w not in _rest and w not in _all]
    if _all:
        _p0 = int(st.get("pi2", 0)) % len(_all)
        _all = [w for _k, w in enumerate(_all) if _k % SHARD_N == SHARD_I] or _all
        _p0 = int(st.get("pi2", 0)) % len(_all)
        todo = (_all[_p0:] + _all[:_p0])[:n]
        st["pi2"] = (_p0 + len(todo)) % len(_all)
    else:
        todo = []
        print("オーナーの売れた語が無い（または期限切れ）ので探さない")
else:
    # 12/17 17:45 オーナー「教科書通に戻して」：教科書 第3章「キーワードリストは育つもの」。売れた語（期限の中）を先に半分、
    # 残りはふだんの検索語（検索語.json）。どちらも休ませた言葉は探さない。何本かで回すときは言葉を分ける
    _rest = set(((load_json(os.path.join(D, "休ませる言葉.json"), {}) or {}).get("休み") or {}).keys())
    _sold = [w for w in (_pri.get("語") or []) if w not in _rest] if (_pri.get("期限") or "9999") >= _dt.datetime.now().strftime("%Y-%m-%d %H:%M") else []
    _base = [w for w in WORDS if w not in _rest and w not in _sold]
    _sold = [w for _k, w in enumerate(_sold) if _k % SHARD_N == SHARD_I] or _sold
    _base = [w for _k, w in enumerate(_base) if _k % SHARD_N == SHARD_I] or _base
    k = max(1, n // 2) if _base else n
    head = []
    if _sold:
        _p0 = int(st.get("pi2", 0)) % len(_sold)
        head = (_sold[_p0:] + _sold[:_p0])[:k]
        st["pi2"] = (_p0 + len(head)) % len(_sold)
    tail = []
    if _base:
        _b0 = int(st.get("bi", 0)) % len(_base)
        tail = (_base[_b0:] + _base[:_b0])[: max(0, n - len(head))]
        st["bi"] = (_b0 + len(tail)) % len(_base)
    todo = head + tail
q = {c["id"]: c for c in load_json(QP, []) if time.time() - c.get("t", 0) < 3 * 86400}
out = {"時刻": jst(), "検索": 0, "一覧の品": 0, "選んだ": [], "止めた": "", "外した": {}}

from playwright.sync_api import sync_playwright
# 12/15 19:41 オーナー「Yahoo!フリマ・ラクマも探して」：時刻表 <種類>の地引網 → 仕入れ先（はじめはメルカリだけ）
SRCS = tt.get("仕入れ先") or ["メルカリ"]
from flea_sweep import Polite, parse as yparse, HOST as YHOST
from stock_watch import CART_TXT
from judge_list import more_photos
from judge_list_rules import reserved   # 12/19 07:07 オーナー「C」：「〜様」「専用」の出品は外す
YFM = Polite(float(tt.get("Yahoo!フリマの間_秒", 6)), YHOST) if "Yahoo!フリマ" in SRCS else None
# 12/19 13:12 オーナー「Yahooオークションも仕入れ先に入れて！ここも利益取りますから！ただし即購入だけ!オークションは省いて！」
# ヤフオクは「定額」（isFixedPrice・入札0・今の値段＝即決の値段）の品だけ。Yahoo!フリマの品（isFleamarketItem）は Yahoo!フリマの道で見るので外す
from flea_sweep import YAUC
YAU = Polite(float(tt.get("ヤフオクの間_秒", 6)), YAUC) if "ヤフオク" in SRCS else None
# 12/19 17:15 オーナー「オフモール・トレファク（おすすめ）・まんだらけ」：アニメ・フィギュアの中古の店も仕入れ先に。
# トレファクは検索（q=）で売れた言葉を探す。オフモールは検索ページが robots.txt で禁止なので、ホビーのカテゴリの新着を見て売れた言葉に合う品だけ選ぶ。
from stock_watch import fetch as shop_fetch, judge as shop_judge
SHOP_GAP = float(tt.get("店の間_秒", 4))
TF_PFX = "https://ec.treasure-f.com"


def tf_list(html):
    out = []
    for part in (html or "").split('<li class="pj-search_item">')[1:]:
        m_id = re.search(r'href="/item/(\d+)"', part)
        if not m_id or re.search(r"SOLD|売り切れ", part, re.I):
            continue
        title = " ".join(re.sub(r"<[^>]+>|\s+", " ", t).strip() for t in re.findall(r'<p class="cm-typo_body_a cm-itemlist_text">([\s\S]*?)</p>', part))
        price = int((re.search(r"cm-itemlist_price[^>]*>\s*[￥¥]\s*([\d,]+)", part) or [None, "0"])[1].replace(",", "") or 0)
        if title and price:
            out.append({"url": TF_PFX + "/item/" + m_id.group(1), "title": title, "price": price})
    return out


def tf_photos(html, iid):
    ph = []
    for f in re.findall(r"/images/%s/(?:1500|500|450|340|100)/([^\"'\s]+\.(?:jpe?g|png|webp))" % iid, html or ""):
        u = TF_PFX + "/images/%s/1500/%s" % (iid, f)
        if u not in ph:
            ph.append(u)
    return ph


def ho_list(html):
    out = []
    for part in (html or "").split('<div class="itemcolmn_item')[1:]:
        m_id = re.search(r"netmall\.hardoff\.co\.jp/product/(\d+)/", part)
        if not m_id or re.search(r"sold|売り切れ|SOLD OUT", part, re.I):
            continue
        g = lambda cls: re.sub(r"<[^>]+>|\s+", " ", (re.search(r'class="' + cls + r'"[^>]*>([\s\S]*?)</div>', part) or [None, ""])[1]).strip()
        name = " ".join(x for x in (g("item-brand-name"), g("item-name")) if x)
        price = int((re.search(r"item-price-en[^>]*>\s*([\d,]+)", part) or [None, "0"])[1].replace(",", "") or 0)
        if name and price:
            out.append({"url": "https://netmall.hardoff.co.jp/product/%s/" % m_id.group(1), "title": name, "price": price})
    return out


def ho_photos(html):
    ph = []
    for u in re.findall(r"https://[a-z0-9\-]+\.imageflux\.jp/c!/w=1280,h=1280[^\"'\s)]*?/(\d+/[^\"'\s)/]+\.(?:jpe?g|png|webp))", html or ""):
        uu = "https://p1-d9ebd2ee.imageflux.jp/c!/w=1280,h=1280,a=0,u=1,q=75/" + u
        if uu not in ph:
            ph.append(uu)
    return ph


def yauc_list(html):
    """ヤフオクの検索ページ（定額だけ fixed=1）の __NEXT_DATA__ から、すぐ買える品だけ読む。オークション（入札で値段が決まる品）は読まない。"""
    import json as _j
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html or "", flags=re.S)
    if not m:
        return []
    try:
        its = _j.loads(m.group(1))["props"]["pageProps"]["initialState"]["search"]["items"]["listing"]["items"]
    except Exception:
        return []
    out = []
    for x in its:
        bn = int(float(x.get("buyNowPrice") or 0)); pr = int(float(x.get("price") or 0))
        if not x.get("isFixedPrice") or x.get("isFleamarketItem") or int(x.get("bidCount") or 0) > 0 or bn <= 0 or pr != bn:
            continue
        out.append({"url": "https://%s/jp/auction/%s" % (YAUC, x["auctionId"]), "title": x.get("title") or "", "price": bn,
                    "free": bool(x.get("isFreeShipping"))})
    return out


def yauc_item(html):
    """ヤフオクの商品ページの __NEXT_DATA__：出品中か・即決の値段・この品の写真・説明。"""
    import json as _j
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html or "", flags=re.S)
    if not m:
        return None
    try:
        it = _j.loads(m.group(1))["props"]["pageProps"]["initialState"]["item"]["detail"]["item"]
    except Exception:
        return None
    d = it.get("description")
    return {"open": it.get("status") == "open", "bidorbuy": int(float(it.get("bidorbuy") or 0)),
            "photos": [i.get("image") for i in it.get("img") or [] if str(i.get("image") or "").startswith("https://")],
            "desc": " ".join(d) if isinstance(d, list) else str(d or "")}


def wait():
    time.sleep(random.uniform(float(gap[0]), float(gap[1])))


def blocked(txt):
    return bool(re.search(r"ロボットではありません|captcha|アクセスが集中|アクセスを制限|しばらくしてから", txt, re.I))


picked = []
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(locale="ja-JP", user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
    if "オフモール" in SRCS:
        try:
            import sold_match as _sm
            for cid in tt.get("オフモールのカテゴリ") or ["000100090006", "000100090007"]:
                code, oh = shop_fetch("https://netmall.hardoff.co.jp/cate/%s/" % cid)
                time.sleep(SHOP_GAP)
                if code != 200:
                    continue
                out.setdefault("仕入れ先ごと", {}).setdefault("オフモール", 0)
                out["仕入れ先ごと"]["オフモール"] += 1
                for it in ho_list(oh):
                    if it["url"] in st["見た"] or it["price"] < low or NG.search(it["title"]) or kind_bad(it["title"]):
                        continue
                    kw = next((w for w in todo if _sm.ok(w, it["title"]) and not _sm.other_kind(w, it["title"])), None)
                    if kw and not any(it["url"] == x["url"] for x, _ in picked):
                        picked.append(({"title": it["title"][:200], "price": it["price"], "url": it["url"], "src": "オフモール"}, kw))
        except Exception as e:
            out.setdefault("外した", {})["オフモールのエラー"] = str(e)[:80]
    for k, kw in enumerate(todo):
        if time.time() > T_END or len(picked) >= pick_max:
            break
        if k:
            wait()
        try:
            pg.goto("https://jp.mercari.com/search?keyword=%s&status=on_sale" % urllib.parse.quote(kw), wait_until="domcontentloaded", timeout=45000)
            pg.wait_for_timeout(8000)
            if blocked(pg.inner_text("body")[:5000]):
                out["止めた"] = "ロボットの確認・アクセス制限（検索）"; break
            cards = pg.eval_on_selector_all('a[href*="/item/m"]', """els => els.map(e => {
                const n = e.querySelector('[data-testid="thumbnail-item-name"]');
                const p = e.querySelector('[data-testid="item-tile-price"]');
                const img = e.querySelector('img');
                return {href: e.href, name: (n && n.innerText) || (img && img.alt) || '', price: (p && p.innerText) || '', all: e.innerText || ''};
            })""")
        except Exception:
            continue
        out["検索"] += 1
        # 12/15 19:41 オーナー「Yahoo!フリマ・ラクマも探して」：同じ言葉でラクマ（すぐに購入可の品だけ）と Yahoo!フリマも探す
        for c in cards:
            c["src"] = "メルカリ"
        if "ラクマ" in SRCS and time.time() < T_END:
            try:
                wait()
                pg.goto("https://fril.jp/s?query=%s&transaction=selling" % urllib.parse.quote(kw), wait_until="domcontentloaded", timeout=45000)
                pg.wait_for_timeout(4000)
                rh = pg.content()
                if blocked(pg.inner_text("body")[:5000]):
                    out["外した"]["ラクマの確認"] = 1
                else:
                    for tag in re.findall(r'<a [^>]*class="link_search_image"[^>]*>', rh):
                        h = re.search(r'href="(https://item\.fril\.jp/[0-9a-f]+)"', tag)
                        nm = re.search(r'data-rat-item_name="([^"]*)"', tag)
                        pr = re.search(r'data-rat-price="(\d+)"', tag)
                        if h and nm and pr:
                            cards.append({"href": h.group(1), "name": nm.group(1).replace("&amp;", "&"), "price": "¥" + pr.group(1), "all": "", "src": "ラクマ"})
                    out.setdefault("仕入れ先ごと", {}).setdefault("ラクマ", 0)
                    out["仕入れ先ごと"]["ラクマ"] += 1
            except Exception:
                pass
        if "Yahoo!フリマ" in SRCS and time.time() < T_END:
            try:
                code, yh = YFM.get("/search/" + urllib.parse.quote(kw) + "?open=1")
                if code == 200:
                    for it in yparse(yh):
                        cards.append({"href": it["url"], "name": it["title"], "price": "¥%d" % it["price"], "all": "", "src": "Yahoo!フリマ"})
                    out.setdefault("仕入れ先ごと", {}).setdefault("Yahoo!フリマ", 0)
                    out["仕入れ先ごと"]["Yahoo!フリマ"] += 1
            except Exception:
                pass
        if "ヤフオク" in SRCS and YAU and time.time() < T_END:
            try:
                code, ah = YAU.get("/search/search?p=" + urllib.parse.quote(kw) + "&s1=new&o1=d&fixed=1")
                if code == 200:
                    for it in yauc_list(ah):
                        cards.append({"href": it["url"], "name": it["title"], "price": "¥%d" % it["price"], "all": "", "src": "ヤフオク", "free": it["free"]})
                    out.setdefault("仕入れ先ごと", {}).setdefault("ヤフオク", 0)
                    out["仕入れ先ごと"]["ヤフオク"] += 1
            except Exception:
                pass
        if "トレファク" in SRCS and time.time() < T_END:
            try:
                code, th = shop_fetch(TF_PFX + "/search?q=%s&order=newarrival&number=90&step=1" % urllib.parse.quote(kw))
                time.sleep(SHOP_GAP)
                if code == 200:
                    for it in tf_list(th):
                        cards.append({"href": it["url"], "name": it["title"], "price": "¥%d" % it["price"], "all": "", "src": "トレファク"})
                    out.setdefault("仕入れ先ごと", {}).setdefault("トレファク", 0)
                    out["仕入れ先ごと"]["トレファク"] += 1
            except Exception:
                pass
        for c in cards:
            href = re.sub(r"^(https://jp\.mercari\.com/item/m\d+).*$", r"\1", c["href"].split("?")[0])
            if href in st["見た"] or any(href == x["url"] for x, _ in picked) or re.search(r"SOLD|売り切れ", c.get("all") or ""):
                continue
            pt = (c.get("price") or "").replace("\n", " ")
            yen = re.search(r"[¥￥]\s?([\d,]+)", pt); usd = re.search(r"US\$\s?([\d,.]+)", pt)
            v = int(yen.group(1).replace(",", "")) if yen else (int(float(usd.group(1).replace(",", "")) * FX) if usd else 0)
            title = re.sub(r"のサムネイル$", "", (c.get("name") or "").strip()).replace("\n", " ")
            if not v or not title:
                continue
            out["一覧の品"] += 1
            if v < low:
                continue
            m = NG.search(title) or kind_bad(title) or reserved(title)
            if m:
                k = m.group(0) if hasattr(m, "group") else str(m)
                out["外した"][k] = out["外した"].get(k, 0) + 1
                continue
            if sum(1 for x, w in picked if w == kw and x["src"] == c.get("src", "メルカリ")) >= int(tt.get("1語・1仕入れ先に選ぶ上限_件", 3)):
                continue   # 1つの言葉で1つの仕入れ先から選びすぎない（商品ページを開くのに時間がかかり、検索が1回で終わっていた）
            picked.append(({"title": title[:200], "price": v, "url": href, "src": c.get("src", "メルカリ"), "free": c.get("free")}, kw))
            if len(picked) >= pick_max:
                break
    for it, kw in picked:
        if out["止めた"] or time.time() > T_END + 240:
            break
        if it["src"] == "ヤフオク":   # ヤフオク（定額だけ）：商品ページで 出品中・即決の値段が同じ・この品の写真3枚以上 を確かめる
            try:
                code, ah = YAU.get(it["url"].replace("https://" + YAUC, ""))
                st["見た"][it["url"]] = jst()
                d = yauc_item(ah) if code == 200 else None
                if not d or not d["open"] or d["bidorbuy"] != it["price"]:
                    continue
                if NG.search(it["title"]) or kind_bad(it["title"]) or reserved(it["title"]) or reserved(d["desc"][:300]):
                    continue
                ph = d["photos"]
                aid = re.search(r"/auction/([a-z]?\d+)", it["url"])
                if not aid or len(ph) < 3:
                    continue
                cid = {"goods": "ag:", "game": "gm:", "card": "tc:", "apparel": "ap:", "toy": "ty:"}.get(KIND, "fg:") + aid.group(1)
                q[cid] = {"id": cid, "title": it["title"], "price": it["price"], "url": it["url"], "photos": ph[:24],
                          "dom": 0 if (it.get("free") or re.search(r"送料無料|送料込み|出品者負担", d["desc"])) else int(tt.get("送料別の国内送料_円", 1000)),
                          "説明": re.sub(r"\s+", " ", d["desc"])[:1500], "src": "ヤフオク", "検索語": kw, "t": time.time()}
                out["選んだ"].append({"商品名": it["title"][:60], "値段": it["price"], "URL": it["url"], "仕入れ先": "ヤフオク"})
            except Exception:
                pass
            continue
        if it["src"] in ("トレファク", "オフモール"):   # 店：商品ページで在庫（カート）・この品の写真3枚以上・説明を確かめる
            try:
                code, sh = shop_fetch(it["url"])
                time.sleep(SHOP_GAP)
                st["見た"][it["url"]] = jst()
                ok, _why = shop_judge(code, sh)
                if not ok:
                    continue
                if it["src"] == "トレファク":
                    iid = it["url"].rstrip("/").rsplit("/", 1)[-1]
                    ph = tf_photos(sh, iid)
                else:
                    ph = ho_photos(sh)
                txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", sh or "", flags=re.I)))
                if len(ph) < 3 or NG.search(it["title"]) or kind_bad(it["title"]):
                    continue
                pid = re.search(r"/(?:item|product)/(\d+)", it["url"]).group(1)
                cid = {"goods": "ag:", "game": "gm:", "card": "tc:", "apparel": "ap:", "toy": "ty:"}.get(KIND, "fg:") + ("tf" if it["src"] == "トレファク" else "ho") + pid
                q[cid] = {"id": cid, "title": it["title"], "price": it["price"], "url": it["url"], "photos": ph[:24],
                          "dom": int(tt.get("店の国内送料_円", 1000)), "説明": txt[:1500], "src": it["src"], "検索語": kw, "t": time.time()}
                out["選んだ"].append({"商品名": it["title"][:60], "値段": it["price"], "URL": it["url"], "仕入れ先": it["src"]})
            except Exception:
                pass
            continue
        if it["src"] == "Yahoo!フリマ":   # Yahoo!フリマ：商品ページを読み（判定と出品と同じ読み方）、販売中とこの品の写真3枚以上を確かめる
            try:
                code, yh = YFM.get(it["url"].replace("https://" + YHOST, ""))
                st["見た"][it["url"]] = jst()
                if code != 200 or not CART_TXT.search(yh):   # 買えるボタンが無い＝売り切れ・取引中
                    continue
                yt = re.sub(r"<[^>]+>", " ", yh)
                if NG.search(it["title"]) or kind_bad(it["title"]) or reserved(it["title"]):
                    continue
                zid = re.search(r"/item/(z\d+)", it["url"])
                ph = more_photos({"url": it["url"], "title": it["title"], "photos": []})
                if not zid or len(ph) < 3:
                    continue
                cid = {"goods": "ag:", "game": "gm:", "card": "tc:", "apparel": "ap:", "toy": "ty:"}.get(KIND, "fg:") + zid.group(1)
                q[cid] = {"id": cid, "title": it["title"], "price": it["price"], "url": it["url"], "photos": ph[:24],
                          "dom": 0 if re.search(r"送料込み|送料無料|出品者負担", yt) else int(tt.get("送料別の国内送料_円", 1000)),
                          "説明": re.sub(r"\s+", " ", yt)[:1500], "src": "Yahoo!フリマ", "検索語": kw, "t": time.time()}
                out["選んだ"].append({"商品名": it["title"][:60], "値段": it["price"], "URL": it["url"], "仕入れ先": "Yahoo!フリマ"})
            except Exception:
                pass
            continue
        wait()
        try:
            pg.goto(it["url"], wait_until="domcontentloaded", timeout=45000)
            pg.wait_for_timeout(5000)
            t = pg.inner_text("body")[:40000]; html = pg.content()
        except Exception:
            continue
        if it["src"] == "ラクマ":   # ラクマ：すぐに購入可の品だけ（購入申請の品は出さない・11/24 09:54・12/15 19:42 オーナー「ラクマは即買いできる場所限定」）
            if blocked(t[:5000]):
                out["止めた"] = "ロボットの確認・アクセス制限（ラクマの商品ページ）"; break
            st["見た"][it["url"]] = jst()
            if re.search(r"SOLD ?OUT", t[:4000]) or "購入に進む" not in t or "購入申請" in t:
                if "購入申請" in t:
                    out["外した"]["購入申請（ラクマ）"] = out["外した"].get("購入申請（ラクマ）", 0) + 1
                continue
            name = (pg.title() or "").split("の通販")[0] or it["title"]
            desc = item_desc(pg, t, html)
            if NG.search(name) or NG.search(desc or "") or kind_bad(name) or reserved(name, desc or ""):
                continue
            og = (re.findall(r'property="og:image"[^>]*content="([^"]+)"', html) or re.findall(r'content="([^"]+)"[^>]*property="og:image"', html) or [""])[0]
            rmid = re.search(r"img\.fril\.jp/img/(\d+)/", og)
            ph = []
            for u in re.findall(r"https://img\.fril\.jp/img/\d+/l/[^\"'\s?]+", html):
                if (not rmid or "/img/%s/" % rmid.group(1) in u) and u not in ph:
                    ph.append(u)
            if len(ph) < 3:
                continue
            cid = {"goods": "ag:", "game": "gm:", "card": "tc:", "apparel": "ap:", "toy": "ty:"}.get(KIND, "fg:") + "rm" + it["url"].rsplit("/", 1)[-1]
            q[cid] = {"id": cid, "title": name, "price": it["price"], "url": it["url"], "photos": ph[:24],
                      "dom": 0 if "送料込" in t else int(tt.get("送料別の国内送料_円", 1000)), "説明": desc,
                      "src": "ラクマ", "検索語": kw, "t": time.time()}
            out["選んだ"].append({"商品名": name[:60], "値段": it["price"], "URL": it["url"], "仕入れ先": "ラクマ"})
            continue
        if blocked(t[:5000]):
            out["止めた"] = "ロボットの確認・アクセス制限（商品ページ）"; break
        st["見た"][it["url"]] = jst()
        if re.search(r"売り切れました|SOLD ?OUT|削除されています", t[:6000]) or "購入手続きへ" not in t:
            continue
        mid = re.search(r"/item/(m\d+)", it["url"])
        jp = re.search(r'product:price:amount"\s+content="(\d+)"', html) or re.search(r'content="(\d+)"\s+name="product:price:amount"', html)
        if not mid or not jp:
            continue
        it["price"] = int(jp.group(1))
        desc = item_desc(pg, t, html)
        name = re.sub(r"\s*(by メルカリ|- メルカリ).*$", "", pg.title() or "").strip() or it["title"]
        if it["price"] < low or NG.search(name) or NG.search(desc or "") or kind_bad(name) or reserved(name, desc or ""):
            continue
        photos = []
        for u in re.findall(r"https://static\.mercdn\.net/item/detail/orig/photos/%s_\d+\.jpg" % mid.group(1), html):
            if u not in photos:
                photos.append(u)
        if len(photos) < 3:
            continue
        cid = {"goods": "ag:", "game": "gm:", "card": "tc:", "apparel": "ap:", "toy": "ty:"}.get(KIND, "fg:") + mid.group(1)
        q[cid] = {"id": cid, "title": name, "price": it["price"], "url": "https://jp.mercari.com/item/" + mid.group(1), "photos": photos[:24],
                  "dom": 0 if re.search(r"送料込み|送料無料", t) else int(tt.get("送料別の国内送料_円", 1000)), "説明": desc,
                  "src": "メルカリ", "検索語": kw, "t": time.time()}
        out["選んだ"].append({"商品名": name[:60], "値段": it["price"], "URL": q[cid]["url"]})
    b.close()
st["見た"] = dict(list(st["見た"].items())[-8000:])
save_json(SP, st)
save_json(QP, sorted(q.values(), key=lambda c: -c["t"])[: int(tt.get("候補の上限_件", 1000))])
save_json(os.path.join(D, "最後%s.json" % SUF), out)
_mn = tt.get("品の間の最短_秒", [5, 9])
if out["止めた"]:
    _g = [min(30.0, float(gap[0]) * 1.5), min(50.0, float(gap[1]) * 1.5)]
else:
    _g = [max(float(_mn[0]), float(gap[0]) * 0.85), max(float(_mn[1]), float(gap[1]) * 0.85)]
save_json(_SPP, {"時刻": jst(), "品の間_秒": [round(_g[0], 1), round(_g[1], 1)], "前の回": "止められた" if out["止めた"] else "ふつう"})
msg = "【" + NAME + "の地引網" + ("（%d/%d）" % (SHARD_I + 1, SHARD_N) if SHARD_N > 1 else "") + "】%s 検索 %d回・一覧 %d品・候補に %d品（候補の合計 %d）" % (jst(), out["検索"], out["一覧の品"], len(out["選んだ"]), len(q))
if len(SRCS) > 1:
    import collections as _c
    msg += "\n仕入れ先ごとの候補：" + "・".join("%s %d" % kv for kv in _c.Counter(x.get("仕入れ先", "メルカリ") for x in out["選んだ"]).items())
if out["止めた"]:
    msg += "\n⛔ 止めた：" + out["止めた"]; notify(msg)
print(msg)
