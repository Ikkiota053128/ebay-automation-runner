"""メルカリの地引網（GitHub の中のブラウザ・Playwright）。rakuma_sweep と同じ作り。
11/29 06:52 オーナー「メルカリは利益が出やすいから、どんどん自動リサーチして！」（メルカリの規約は 11/21 19:04「規約は承知済み」）。
集めた品は judge_list が判定し、出すかどうかは今までどおり 時刻表 判定と出品 → メルカリの自動出品_1日（0 の間は GO確認待ち）で決まる。
- 型番リスト（data/型番リスト_スナップショット.csv）を順番に、1回 時刻表 メルカリの地引網 → 1回の型番_件 ずつ「メーカー 型番」で検索（販売中だけ）。
- 一覧の品を、店の地引網と同じ決まり（shop_sweep.keep：型番が商品名にある・付属品/ジャンク/レンタルでない・仕入れ上限以下）で選ぶ。
- 選んだ品は商品ページを開いて写真（この品の写真だけ）を集め、data/メルカリ/送る待ち.json に入れる → 判定と出品（judge_list）が判定（SKU の頭 GMC）。
- ページを開く間は 品の間_秒（はじめ 20〜35秒）。ロボットの確認・アクセス制限が出たらその場でやめる。
- 在庫の見回りは mercari_watch。"""
import json, os, random, re, sys, time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from page_desc import item_desc
from common import ROOT, jst, load_json, save_json, read_ledger, timetable, notify
from flea_sweep import load_models
from shop_sweep import keep
from common import settings
FX = float((settings().get("値付けの式_第5章") or {}).get("為替_円per米ドル") or 150)

tt = timetable("メルカリの地引網") or {}
if tt.get("実行") is False:
    print("止めている")
    sys.exit(0)
SP = os.path.join(ROOT, "data", "メルカリ", "状態.json")
QP = os.path.join(ROOT, "data", "メルカリ", "送る待ち.json")
st = load_json(SP, {"i": 0, "見た": {}})
models = load_models()
listed = {re.sub(r"[^A-Z0-9]", "", (r.get("タイトル") or "").split(" ")[1].upper()) for r in read_ledger()
          if r.get("状態") == "出品中" and len((r.get("タイトル") or "").split(" ")) > 1}
n = int(tt.get("1回の型番_件", 20))
gap = tt.get("品の間_秒", [20, 35])
# 12/10 20:27 オーナー「もっとスピード速くして！」「止められたら、スピード落とせばいい」：
# 待ち時間を前の回の結果で変える（止められなかったら0.85倍・最短 品の間_最短_秒、止められたら1.5倍・最長 品の間_最長_秒）
SPEED_P = os.path.join(ROOT, "data", "メルカリ", "速さ.json")
_spd = load_json(SPEED_P, {}) or {}
if _spd.get("品の間_秒"):
    gap = _spd["品の間_秒"]
T_END = time.time() + 60 * float(tt.get("時間の上限_分", 24))   # 時間切れで回が止められて、集めた品が消えないように
pick_max = int(tt.get("1回に選ぶ上限_件", 15))
i0 = int(st.get("i", 0)) % max(1, len(models))
todo = [m for m in (models[i0:] + models[:i0]) if re.sub(r"[^A-Z0-9]", "", m["model"].upper()) not in listed][:n]
st["i"] = (i0 + n) % max(1, len(models))
# 12/04 21:23 オーナー「明日これを中心に自動リサーチして！」：売れた型番を毎回先頭で探す（期限まで・出品中の型番は外す）
from sold_first import put_first
from flea_sweep import compile_models as _cm
todo, _ns = put_first(todo, _cm, skip=lambda m: re.sub(r"[^A-Z0-9]", "", m["model"].upper()) in listed)
# 12/10 21:05：売れた型番（61型番）を毎回ぜんぶ先頭で探していて、毎回同じ品ばかり見て新しい品を選べていなかった（ラクマ 1232品見て0品・AIの見落とし）。
# 売れた型番は1回の半分までにして順に回し、残りはふだんの型番を探す
_sf, _rest = todo[:_ns], todo[_ns:]
if _sf:
    _k = int(st.get("sf_i", 0)) % len(_sf)
    _sf = (_sf[_k:] + _sf[:_k])[:max(1, n // 2)]
    st["sf_i"] = _k + len(_sf)
todo = (_sf + _rest)[:n]
out = {"時刻": jst(), "検索": 0, "一覧の品": 0, "選んだ": [], "止めた": ""}
q = {c["id"]: c for c in load_json(QP, [])}
now_t = time.time()
q = {k: v for k, v in q.items() if now_t - v.get("t", 0) < 3 * 86400}   # 3日で捨てる

from playwright.sync_api import sync_playwright



def wait():
    time.sleep(random.uniform(float(gap[0]), float(gap[1])))


def blocked(txt):
    return bool(re.search(r"ロボットではありません|captcha|アクセスが集中|アクセスを制限|しばらくしてから", txt, re.I))


picked = []
SEEN = []
SRC_NAME = "メルカリ"
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(locale="ja-JP", user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
    for k, m in enumerate(todo):
        if time.time() > T_END:
            out["時間切れ"] = True
            break
        if k:
            wait()
        kw = ("%s %s" % (m["maker"], m["model"])).strip()
        try:
            pg.goto("https://jp.mercari.com/search?keyword=%s&status=on_sale" % urllib.parse.quote(kw), wait_until="domcontentloaded", timeout=45000)
            pg.wait_for_timeout(8000)
            if blocked(pg.inner_text("body")[:5000]):
                out["止めた"] = "ロボットの確認・アクセス制限（検索）"
                break
            cards = pg.eval_on_selector_all('a[href*="/item/m"]', """els => els.map(e => {
                const n = e.querySelector('[data-testid="thumbnail-item-name"]');
                const p = e.querySelector('[data-testid="item-tile-price"]');
                const img = e.querySelector('img');
                return {href: e.href, name: (n && n.innerText) || (img && img.alt) || '', price: (p && p.innerText) || '', text: e.innerText || ''};
            })""")
            for c in cards:   # GitHub は米国から見るので、一覧の値段は US$ のことが多い → 為替で円の目安にする（正しい円は商品ページで読む）
                pt = (c.get("price") or "").replace("\n", " ")
                yen = re.search(r"[¥￥]\s?([\d,]+)", pt)
                usd = re.search(r"US\$\s?([\d,.]+)", pt)
                v = int(yen.group(1).replace(",", "")) if yen else (int(float(usd.group(1).replace(",", "")) * FX) if usd else 0)
                c["name"] = re.sub(r"のサムネイル$", "", (c.get("name") or "").strip())
                c["text"] = ("¥%d" % v) if v else ""
                if re.search(r"売り切れ|SOLD", c.get("text_all", "") + (c.get("text") or "")):
                    c["text"] += " SOLD OUT"
            out.setdefault("件数", {})[kw] = len(cards)
            if not out.get("見本"):
                out["見本"] = cards[:3]
        except Exception as e:
            continue
        out["検索"] += 1
        seen_href = set()
        for c in cards:
            href = c["href"].split("?")[0]
            if href in seen_href or href in st["見た"]:
                continue
            seen_href.add(href)
            txt = c.get("text") or ""
            if re.search(r"SOLD ?OUT", txt):
                continue
            href = re.sub(r"^(https://jp\.mercari\.com/item/m\d+).*$", r"\1", href)
            pm = re.search(r"¥\s?([\d,]+)", txt)
            title = (c.get("name") or "").replace("\n", " ").strip() or re.sub(r"¥\s?[\d,]+", "", txt).replace("\n", " ").strip()
            if not pm or not title:
                continue
            out["一覧の品"] += 1
            it = {"title": title[:200], "price": int(pm.group(1).replace(",", "")), "url": href}
            why = keep(it, m)
            if why == "型番が商品名に無い" and it["price"] >= int(tt.get("仕入れの下限_円", 3000)):
                SEEN.append({"title": it["title"], "price": it["price"], "url": it["url"], "src": SRC_NAME, "t": time.time()})   # 教科書 第3章①：仕入れ先にあってリストに無い型番の種
            if why or it["price"] < int(tt.get("仕入れの下限_円", 3000)):
                continue
            if sum(1 for _, mm in picked if mm["model"] == m["model"]) >= int(tt.get("1型番に選ぶ上限_件", 2)):
                continue   # 同じ型番ばかり選ばない（11/24 15:05）
            picked.append((it, m))
        if len(picked) >= pick_max:
            break
    # 選んだ品は商品ページを開いて、この品の写真と販売中かを確かめる
    for it, m in picked[:pick_max]:
        if out["止めた"] or time.time() > T_END + 240:
            break
        wait()
        try:
            pg.goto(it["url"], wait_until="domcontentloaded", timeout=45000)
            pg.wait_for_timeout(5000)
            t = pg.inner_text("body")[:40000]
            html = pg.content()
        except Exception:
            continue
        if blocked(t[:5000]):
            out["止めた"] = "ロボットの確認・アクセス制限（商品ページ）"
            break
        st["見た"][it["url"]] = jst()
        if re.search(r"売り切れました|SOLD ?OUT|削除されています", t[:6000]) or "購入手続きへ" not in t:
            continue
        mid = re.search(r"/item/(m\d+)", it["url"])
        if not mid:
            continue
        jp = re.search(r'product:price:amount"\s+content="(\d+)"', html) or re.search(r'content="(\d+)"\s+name="product:price:amount"', html)
        if not jp:
            continue   # 円の値段が読めない品は出さない
        it["price"] = int(jp.group(1))
        if keep(it, m) or it["price"] < int(tt.get("仕入れの下限_円", 3000)):
            continue   # 正しい円で、もう一度店の地引網と同じ決まりで見る
        photos = []
        for u in re.findall(r"https://static\.mercdn\.net/item/detail/orig/photos/%s_\d+\.jpg" % mid.group(1), html):
            if u not in photos:
                photos.append(u)
        if len(photos) < 3:
            continue
        name = re.sub(r"\s*(by メルカリ|- メルカリ).*$", "", pg.title() or "").strip()
        cid = "mc:" + mid.group(1)
        q[cid] = {"id": cid, "title": name or it["title"], "price": it["price"], "url": "https://jp.mercari.com/item/" + mid.group(1), "photos": photos[:24],
                  "dom": 0 if re.search(r"送料込み|送料無料", t) else int(tt.get("送料別の国内送料_円", 1000)), "型番": m["model"], "メーカー": m["maker"],
                  "説明": item_desc(pg, t, html), "src": "メルカリ", "cap": int(m.get("cap") or 0), "ratio": 1.0, "t": time.time()}
        out["選んだ"].append({"型番": m["model"], "値段": it["price"], "URL": it["url"]})
    b.close()
_lo, _hi = [float(x) for x in gap]
_mn = tt.get("品の間_最短_秒", [8, 14]); _mx = tt.get("品の間_最長_秒", [30, 50])
if out.get("止めた"):
    _lo, _hi = min(_lo * 1.5, _mx[0]), min(_hi * 1.5, _mx[1])
else:
    _lo, _hi = max(_lo * 0.85, _mn[0]), max(_hi * 0.85, _mn[1])
save_json(SPEED_P, {"品の間_秒": [round(_lo, 1), round(_hi, 1)], "前の回": jst(), "止められた": bool(out.get("止めた"))})
out["次の品の間_秒"] = [round(_lo, 1), round(_hi, 1)]
st["見た"] = dict(list(st["見た"].items())[-5000:])
save_json(SP, st)
_sp = os.path.join(ROOT, "data", "型番リスト", "仕入れ先で見た品.json")   # 11/29 08:46 オーナー「教科書どおり仕入れ先から足して」
_old = [x for x in load_json(_sp, []) if time.time() - x.get("t", 0) < 14 * 86400]
_urls = {x["url"] for x in _old}
save_json(_sp, (_old + [x for x in SEEN if x["url"] not in _urls])[-4000:])
save_json(QP, sorted(q.values(), key=lambda c: -c["t"])[: int(tt.get("送る待ちの上限_件", 600))])
save_json(os.path.join(ROOT, "data", "メルカリ", "最後.json"), out)
msg = "【メルカリの地引網】%s 検索 %d回・一覧 %d品・送る待ちに %d品（待ち合計 %d）" % (jst(), out["検索"], out["一覧の品"], len(out["選んだ"]), len(q))
if out["止めた"]:
    msg += "\n⛔ 止めた：" + out["止めた"]
    notify(msg)
print(msg)
