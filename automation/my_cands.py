"""私の候補（12/17 10:39 オーナー「プログラムにさがさして！これらの商品は重複しゅっぴんありだから、私専用候補のらんつくって！
ここは重複しゅっぴんあり、私のきょうか！できるだけ出品して時間がたった商品を候補にあげて！なければ、少し多々商品！」）。

- 対象：オーナーが渡した2人のセラー（kakerujapan920・kanaharu_select_japan）の重複出品の品（data/判定/重複の研究_<セラー>.json）。
  セラーは data/私の候補/設定.json の「セラー」で足せる。
- 1. eBay（Browse の getItem・読むだけ）で、その品が出品された日を読む（7日ごとに読み直す）。終わった出品は外す。
- 2. 無料の Gemini で、英語のタイトルを日本の仕入れ先で探す言葉（日本語の名前＋カード番号など）と、
     同じ品なら必ずタイトルにある言葉（カード番号・型番）にする（一度作ったら使い回す）。
- 3. 出品されてからいちばん時間がたった品から順に、メルカリ・Yahoo!フリマ・ラクマの販売中を探す（GitHub の中のブラウザ・人の速さ）。
     必ずある言葉が全部タイトルにある品だけを候補にし、安い順に3つまで残す。鑑定（PSA など）のちがう品・まとめ売り・ジャンクは外す。
- 4. 利益の見込み（競合のいちばん安い値段 −$1 で売ったとき・手数料・関税・送料込み）を付けて data/判定/私の候補.json に書く。
- 出品はしない。オーナーが管理画面の「私の候補」で「出品する」を押した品だけ、手動の出品（12/15 08:57 の決まり・重複してよい）で出す。
"""
import datetime as dt, json, os, random, re, sys, time, unicodedata, urllib.parse, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import list_fee, ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, notify, timetable, cur_fx, browse_stopped
import judge
from judge_list_rules import reserved as _rsv

# 12/17 11:46 オーナー「止めたい」：私の候補でも、ポケカなどのトレカ（カード）は探さない・出さない
CARD = re.compile(r"\bcard\b|pokemon|digimon|yu-?gi-?oh|\bpsa\s?\d|\bholo\b|promo\b", re.I)


def is_card(g):
    return (g.get("言葉") or {}).get("kind") == "card" or bool(CARD.search(g.get("タイトル") or ""))

D = os.path.join(ROOT, "data", "私の候補")
CFG = load_json(os.path.join(D, "設定.json"), {}) or {}
SELLERS = CFG.get("セラー") or ["kakerujapan920", "kanaharu_select_japan"]
TP = os.path.join(D, "対象.json")
OUTP = os.path.join(ROOT, "data", "判定", "私の候補.json")
tt = timetable("私の候補") or {}
N = int(tt.get("1回の件数", 15))
T_END = time.time() + 60 * float(tt.get("時間の上限_分", 20))
GAP = tt.get("ページの間_秒") or [10, 16]
H = {"X-EBAY-C-MARKETPLACE-ID": "EBAY_US", "X-EBAY-C-ENDUSERCTX": "contextualLocation=country=US,zip=10001"}
NG = re.compile(r"オリパ|まとめ|引退|大量|ストレージ|スリーブのみ|ローダーのみ|プレイマット|デッキケース|空箱|箱のみ|ジャンク|難あり|訳あり|"
                r"傷あり|折れ|破れ|状態難|状態悪|のみ|中身|箱無し|箱なし|台座|パーツ|非公式|コピー|プロキシ|レプリカ|海外版|海賊版|同人|セット売り|\d+枚セット|\d+点セット|まとめ売り|おまとめ|専用", re.I)
GRADED = re.compile(r"PSA|BGS|ARS|CGC|鑑定", re.I)


def nz(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s or "")).upper()


def build_targets(old):
    """重複の研究から、同じ品（同じ品番か同じタイトル、状態も同じ）の組を作る"""
    by = {g["key"]: g for g in old}
    for s in SELLERS:
        d = load_json(os.path.join(ROOT, "data", "判定", "重複の研究_%s.json" % s), {}) or {}
        groups = {}
        for g in (d.get("同じ品番") or []) + (d.get("同じタイトル") or []):
            sub = collections.defaultdict(list)
            for x in g:
                sub[x["cond"]].append(x)
            for v in sub.values():
                if len(v) > 1:
                    groups[tuple(sorted(str(x["id"]) for x in v))] = v
        final = []
        for k in sorted(groups, key=len, reverse=True):
            if not any(set(k) <= set(f) for f in final):
                final.append(k)
        for k in final:
            v = sorted(groups[k], key=lambda x: x["price"])
            key = s + ":" + ",".join(k)
            g = by.get(key) or {"key": key}
            g.update({"セラー": s, "タイトル": v[0]["title"], "状態": v[0]["cond"], "カテゴリ": v[0].get("cat", ""),
                      "出品": [{"id": str(x["id"]), "値段": x["price"], "url": x.get("url") or "https://www.ebay.com/itm/%s" % x["id"]} for x in v]})
            by[key] = g
    return list(by.values())


def read_dates(eb, groups):
    """出品された日（itemCreationDate）を読む。7日たったら読み直す。終わった出品は外す"""
    n = 0
    for g in groups:
        if g.get("日付を読んだ") and time.time() - g["日付を読んだ"] < 7 * 86400:
            continue
        if browse_stopped():
            break
        live = []
        for x in g["出品"]:
            try:
                _, j = eb.call("GET", "/buy/browse/v1/item/get_item_by_legacy_id?legacy_item_id=" + x["id"], kind="app", headers=H)
                x["出品日"] = (j.get("itemCreationDate") or "")[:10]
                x["値段"] = float((j.get("price") or {}).get("value") or x["値段"])
                live.append(x)
            except EbayError as e:
                if "404" not in err_text(e) and "11001" not in err_text(e):
                    live.append(x)   # 読めないだけの品は残す（10章5）
            n += 1
        g["出品"] = live
        g["日付を読んだ"] = time.time()
        ds = [x["出品日"] for x in live if x.get("出品日")]
        g["いちばん古い出品日"] = min(ds) if ds else ""
    print("出品日を読んだ", n, "品")


PROMPT = """You help a Japanese eBay seller buy items in Japan (Mercari, Yahoo Flea Market, Rakuma) that match these eBay listings.
For each item, answer ONE line of JSON after its "### KEY" line:
{"q": "Japanese search words for Mercari (Japanese product/Pokemon name + card number or model; 2-4 words)", "must": ["tokens that MUST appear in a matching Japanese listing title, e.g. the card number like 235/BW-P or a model number; empty if none"], "kind": "card|figure|game|goods"}
- Use only what the eBay title says. Card numbers keep their exact form (e.g. 045/L-P, 006/015, No.151 -> 151). Do not guess.
Items:
"""


def ask_words(groups):
    from ai_fill import gemini
    need = [g for g in groups if not g.get("言葉")]
    for i in range(0, len(need), 30):
        part = need[i:i + 30]
        txt, _ = gemini(PROMPT + "\n".join("### G%d\n%s" % (k, g["タイトル"]) for k, g in enumerate(part)), None, None,
                        tt.get("モデル") or ["gemini-flash-latest", "gemini-flash-lite-latest", "gemini-2.5-flash", "gemini-2.5-flash-lite"])
        cur = None
        for line in (txt or "").splitlines():
            m = re.match(r"^\s*#+\s*G(\d+)\s*$", line)
            if m:
                cur = int(m.group(1)); continue
            if cur is not None and line.strip().startswith("{"):
                try:
                    a = json.loads(line.strip())
                    if a.get("q"):
                        part[cur]["言葉"] = a
                except Exception:
                    pass
                cur = None
    print("言葉を作った", sum(1 for g in groups if g.get("言葉")), "/", len(groups))


def size(kind):
    return {"card": (80, "15x11x2"), "game": (200, "20x15x4"), "goods": (150, "18x13x4")}.get(kind, (900, "32x22x18"))


def matches(g, title):
    a = g.get("言葉") or {}
    t = nz(title)
    must = [nz(m) for m in (a.get("must") or []) if m and len(nz(m)) >= 3]
    for m in must:
        if re.fullmatch(r"\d+", m):   # 数字だけ（No.249 など）：前後に数字や / が続かないこと（145/165 を 145 と読まない）
            if not re.search(r"(?<![\d/])0*%s(?![\d/])" % m.lstrip("0"), t):
                return False
        elif m not in t:
            return False
    # 名前（探す言葉の最初の言葉）も必ずタイトルにある
    ws = [nz(w) for w in (a.get("q") or "").split() if len(nz(w)) >= 2]
    if ws and ws[0] not in t:
        return False
    if (a.get("kind") or "card") == "card" and not re.search(r"カード|ポケカ|プロモ|PROMO|ホロ|旧裏|デジカ|トレカ", t):
        return False   # カードの品は、カードの品だけ（ぬいぐるみ・フィギュアなどを外す）
    if re.search(r"セット", title) and not re.search(r"\bset\b|\b\d\s?pcs\b", g["タイトル"], re.I):
        return False   # セットの品は、自分の品もセットのときだけ
    else:
        ws = [nz(w) for w in (a.get("q") or "").split() if len(w) >= 2]
        if not ws or not all(w in t for w in ws):
            return False
    if NG.search(title) or _rsv(title):   # 12/19 07:07 オーナー「C」：「〜様」「専用」の出品は外す
        return False
    mine_graded = bool(re.match(r"graded", g.get("状態") or "", re.I) or re.search(r"\b(psa|bgs|cgc)\s?\d", g["タイトル"], re.I))
    if bool(GRADED.search(title)) != mine_graded:   # 鑑定の品と鑑定なしの品は別の品
        return False
    return True


def search(groups, out):
    from playwright.sync_api import sync_playwright
    from flea_sweep import Polite, parse as yparse, HOST as YHOST
    yfm = Polite(float(tt.get("Yahoo!フリマの間_秒", 6)), YHOST)
    st_tbl = load_json(os.path.join(ROOT, "data", "判定", "送料表.json"), {}).get("FedEx") or {}
    f5 = (load_json(os.path.join(ROOT, "店の設定.json"), {}) or {}).get("値付けの式_第5章") or {}
    duty = float(f5.get("米国関税_売値に対する割合") or 0.15)
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(locale="ja-JP", user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
        for g in groups:
            if time.time() > T_END:
                break
            q = (g.get("言葉") or {}).get("q")
            if not q:
                continue
            found = []
            try:
                pg.goto("https://jp.mercari.com/search?keyword=%s&status=on_sale" % urllib.parse.quote(q), wait_until="domcontentloaded", timeout=45000)
                pg.wait_for_timeout(8000)
                body = pg.inner_text("body")[:5000]
                if re.search(r"ロボットではありません|captcha|アクセスが集中|アクセスを制限", body, re.I):
                    out["止めた"] = "メルカリでロボットの確認・アクセス制限"; break
                for c in pg.eval_on_selector_all('a[href*="/item/m"]', """els => els.map(e => {
                        const n = e.querySelector('[data-testid="thumbnail-item-name"]'); const p = e.querySelector('[data-testid="item-tile-price"]');
                        const img = e.querySelector('img'); return {href: e.href, name: (n && n.innerText) || (img && img.alt) || '', price: (p && p.innerText) || '', all: e.innerText || ''};})"""):
                    yen = re.search(r"[¥￥]\s?([\d,]+)", c.get("price") or "")
                    nm = re.sub(r"のサムネイル$", "", (c.get("name") or "").strip())
                    if yen and nm and not re.search(r"SOLD|売り切れ", c.get("all") or ""):
                        found.append({"仕入れ先": "メルカリ", "商品名": nm[:120], "値段": int(yen.group(1).replace(",", "")),
                                      "url": re.sub(r"^(https://jp\.mercari\.com/item/m\d+).*$", r"\1", c["href"].split("?")[0])})
            except Exception as e:
                print("メルカリ", q, str(e)[:100])
            time.sleep(random.uniform(*GAP))
            try:
                code, yh = yfm.get("/search/" + urllib.parse.quote(q) + "?open=1")
                if code == 200:
                    for it in yparse(yh):
                        found.append({"仕入れ先": "Yahoo!フリマ", "商品名": it["title"][:120], "値段": it["price"], "url": it["url"]})
            except Exception as e:
                print("Yahoo!フリマ", q, str(e)[:100])
            try:
                pg.goto("https://fril.jp/s?query=%s&transaction=selling" % urllib.parse.quote(q), wait_until="domcontentloaded", timeout=45000)
                pg.wait_for_timeout(4000)
                rh = pg.content()
                for tag in re.findall(r'<a [^>]*class="link_search_image"[^>]*>', rh):
                    h = re.search(r'href="(https://item\.fril\.jp/[0-9a-f]+)"', tag)
                    nm = re.search(r'data-rat-item_name="([^"]*)"', tag)
                    pr = re.search(r'data-rat-price="(\d+)"', tag)
                    if h and nm and pr:
                        found.append({"仕入れ先": "ラクマ", "商品名": nm.group(1).replace("&amp;", "&")[:120], "値段": int(pr.group(1)), "url": h.group(1)})
            except Exception as e:
                print("ラクマ", q, str(e)[:100])
            out["探した"] += 1
            kind = (g.get("言葉") or {}).get("kind") or "card"
            w, box = size(kind)
            ship = judge.ship_fedex(w, box, st_tbl) or 0
            sell = round(min(x["値段"] for x in g["出品"]) - 1, 2) if g["出品"] else 0
            ok = []
            for x in found:
                if not matches(g, x["商品名"]) or any(x["url"] == y["url"] for y in ok):
                    continue
                d = {"cost": x["値段"], "dom": 0, "ship": ship, "fee": list_fee(), "duty": duty, "fixed": 0, "fx": cur_fx()}
                pr, rate = judge.profit(sell, d) if sell > 0 else (0, 0)
                ok.append(dict(x, 利益の見込み_円=pr, 利益率=round(rate, 3)))
            ok.sort(key=lambda x: x["値段"])
            # 利益の下限（5%・1,500円）に届く品だけを候補にする。届かないときは、いちばん安い品を「参考」に残す
            good = [x for x in ok if x["利益の見込み_円"] >= 1500 and x["利益率"] >= 0.05]
            g["仕入れ候補"] = good[:3]
            g["いちばん安い仕入れ先"] = ok[0] if ok else None
            g["最後に探した"] = jst()
            g["売るときの値段の目安_ドル"] = sell
            g["送料の見込み_円"] = ship
            if good:
                out["見つけた"] += 1
            print("探した", g["タイトル"][:50], "→", len(found), "件中", len(ok), "件")
            time.sleep(random.uniform(*GAP))
        b.close()


def main():
    old = load_json(TP, []) or []
    allg0 = groups = build_targets(old)
    eb = Ebay()
    if eb.ready():
        read_dates(eb, groups)
    try:
        ask_words(groups)
    except Exception as e:
        print("Gemini", str(e)[:150])
    save_json(TP, groups)
    groups = [g for g in groups if g["出品"] and not is_card(g)]
    # いちばん時間がたった品から（出品日の古い順）。まだ探していない品・前に探してから時間がたった品を先に
    order = sorted(groups, key=lambda g: (g.get("いちばん古い出品日") or "9999", g.get("最後に探した") or ""))
    last = load_json(os.path.join(D, "状態.json"), {}) or {}
    i0 = int(last.get("i", 0)) % max(1, len(order))
    todo = (order[i0:] + order[:i0])[:N]
    out = {"時刻": jst(), "探した": 0, "見つけた": 0, "止めた": ""}
    search(todo, out)
    save_json(os.path.join(D, "状態.json"), {"i": (i0 + out["探した"]) % max(1, len(order)), "時刻": jst()})
    save_json(TP, allg0)
    today = dt.date.today()

    def days(g):
        try:
            return (today - dt.date.fromisoformat(g.get("いちばん古い出品日"))).days
        except Exception:
            return None
    allg = [g for g in allg0 if g["出品"] and not is_card(g)]
    rows = []
    for g in sorted(allg, key=lambda g: (0 if any(x.get("利益の見込み_円", 0) >= 1500 and matches(g, x["商品名"]) for x in g.get("仕入れ候補") or []) else 1, g.get("いちばん古い出品日") or "9999")):
        rows.append({"key": g["key"], "セラー": g["セラー"], "タイトル": g["タイトル"], "状態": g.get("状態"), "競合の出品数": len(g["出品"]),
                     "競合の値段": [x["値段"] for x in g["出品"]], "競合のURL": [x["url"] for x in g["出品"]],
                     "いちばん古い出品日": g.get("いちばん古い出品日"), "出品からの日数": days(g),
                     "探す言葉": (g.get("言葉") or {}).get("q"), "必ずある言葉": (g.get("言葉") or {}).get("must"),
                     "売るときの値段の目安_ドル": g.get("売るときの値段の目安_ドル"), "仕入れ候補": [x for x in (g.get("仕入れ候補") or []) if x.get("利益の見込み_円", 0) >= 1500 and x.get("利益率", 0) >= 0.05 and matches(g, x["商品名"])], "いちばん安い仕入れ先": g.get("いちばん安い仕入れ先"),
                     "最後に探した": g.get("最後に探した")})
    save_json(OUTP, {"時刻": jst(), "品": rows})
    msg = "【私の候補】%s 探した %d品・仕入れ先が見つかった %d品（候補のある品の合計 %d）" % (
        jst(), out["探した"], out["見つけた"], sum(1 for r in rows if r["仕入れ候補"]))
    if out["止めた"]:
        msg += "\n⛔ 止めた：" + out["止めた"]
    print(msg)
    if out["見つけた"] or out["止めた"]:
        notify(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
