"""仕入れ先から型番を足す（教科書 第3章「キーワードリストは育つもの」①：知っているブランドの、知らない型番）。
11/29 08:46 オーナー「教科書どおり仕入れ先から足して」。
- 種：仕入れ先の地引網が見た「リストに無い型番」の品
  ・data/型番リスト/仕入れ先で見た品.json（メルカリ・ラクマの地引網が検索で見たほかの型番の品）
  ・data/フリマ新着/リスト外の候補.json（Yahoo!フリマ・ヤフオクの新着で、リストに無い型番の品）
- 商品名から「メーカー＋型番」を読む（flea_sweep.guess_model・型番リストにあるメーカーだけ）。
- 外す：決めごとA・付属品/ジャンク/本・大きい品・リールの大きさの記号・3,000円未満・もう型番リストにある型番。
- eBay で確かめる（Browse の件数・eBay の画面は開かない）：即決の出品で、商品名にその型番がある本体が 3件以上、値段（送料こみ）の真ん中が $70 以上。
- data/型番リスト/仕入れ先から足す.json：{"本番": false} はドライラン（足す予定を data/型番リスト/仕入れ先から足す_結果.json と Discord に）。本番は data/型番リスト/追加.json に足す。
- 1回に確かめる上限・足す上限は 時刻表 仕入れ先から型番を足す。"""
import collections, os, re, statistics, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, notify, timetable, browse_stopped, num
import flea_sweep as fs
from flea_sweep import gas_get_models
from model_grow import BIG, mkey, size_code
from price_adjust import JUNK, BOOK, ACC
import judge
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "judge_list.py"), encoding="utf-8").read()
exec(_src[_src.index("HEAVY = re.compile"):_src.index("DIGI = re.compile")])   # 大きい・重い品の見分けは判定と出品と同じ（11/28 10:44）
PARTS = re.compile(r"ディスプレイオーディオ|カーナビ|DURA-?ACE|デュラエース|ULTEGRA|アルテグラ|ディレイラー|キャリパー|替刃|替え刃|内刃|外刃|交換用|イヤーパッド|イヤーピース|marvel|マーベル|ディズニー|スター・?ウォーズ", re.I)
MAX_USD = float((timetable("判定と出品") or {}).get("出さない売値の上限_ドル") or 1000)

tt = timetable("仕入れ先から型番を足す") or {}
CFG_P = os.path.join(ROOT, "data", "型番リスト", "仕入れ先から足す.json")
ADD_P = os.path.join(ROOT, "data", "型番リスト", "追加.json")
OUT_P = os.path.join(ROOT, "data", "型番リスト", "仕入れ先から足す_結果.json")
cfg = load_json(CFG_P, {"本番": False})
live = bool(cfg.get("本番"))
n_check = int(tt.get("1回に確かめる上限_件", 80))
cap = int(tt.get("1回に足す上限_件", 40))
min_n, min_med = int(tt.get("eBayの出品の最低件数", 3)), float(tt.get("eBayの値段の真ん中の下限_ドル", 70))

gas = gas_get_models() or load_json(os.path.join(ROOT, "data", "型番リスト", "GASの写し.json"), {"models": []})
add = load_json(ADD_P, [])
allm = list(gas.get("models") or []) + add
fs.MAKERS.update(str(m.get("maker", "")).strip().upper() for m in allm if len(str(m.get("maker", "")).strip()) >= 3)
have = {mkey(m.get("model")) for m in allm}
checked = load_json(os.path.join(ROOT, "data", "型番リスト", "仕入れ先から足す_見た型番.json"), {})   # 一度 eBay で確かめた型番は30日見ない
checked = {k: v for k, v in checked.items() if time.time() - v.get("t", 0) < 30 * 86400}

seen = load_json(os.path.join(ROOT, "data", "型番リスト", "仕入れ先で見た品.json"), []) + \
    [{"title": c.get("title"), "price": num(c.get("price")) or 0, "url": c.get("url"), "src": c.get("src")} for c in load_json(os.path.join(ROOT, "data", "フリマ新着", "リスト外の候補.json"), [])]
out = {"時刻": jst(), "本番": live, "見た品": len(seen), "外した": collections.Counter(), "候補の型番": 0, "確かめた": 0, "足す": [], "足さない": []}
cand = {}
for x in seen:
    t = str(x.get("title") or "")
    if (num(x.get("price")) or 0) < int(tt.get("仕入れの下限_円", 3000)):
        out["外した"]["3,000円未満"] += 1
        continue
    if judge.RULE_OUT.search(t):
        out["外した"]["決めごとA"] += 1
        continue
    if JUNK.search(t) or BOOK.search(t) or BIG.search(t) or PARTS.search(t) or BIG_ALWAYS.search(t) or (HEAVY.search(t) and not LIGHT.search(t)):
        out["外した"]["付属品・ジャンク・本・大きい品"] += 1
        continue
    g = fs.guess_model(t)
    if not g:
        out["外した"]["型番が読めない"] += 1
        continue
    mk, md = g
    if (mk.upper() == "SHIMANO" and re.match(r"(BR|RD|FD|ST|FC|CS|WH|SL|PD|BL|SM)-", md.upper())) or (mk.upper() == "PANASONIC" and re.match(r"ES\d{4}$", md.upper())):
        out["外した"]["自転車の部品・シェーバーの替刃"] += 1   # 型番の形で分かる部品
        continue
    if judge.is_acc_ja(t, md):
        out["外した"]["付属品・ジャンク・本・大きい品"] += 1
        continue
    if size_code(mk, md):
        out["外した"]["リールの大きさの記号"] += 1
        continue
    k = mkey(md)
    if k in have:
        out["外した"]["もう型番リストにある"] += 1
        continue
    c = cand.setdefault(k, {"maker": mk, "model": md, "見た数": 0, "仕入れ先": collections.Counter(), "値段_円": [], "例": t[:80]})
    c["見た数"] += 1
    c["仕入れ先"][x.get("src") or "?"] += 1
    c["値段_円"].append(num(x.get("price")) or 0)
out["候補の型番"] = len(cand)
todo = sorted([c for k, c in cand.items() if k not in checked], key=lambda c: -c["見た数"])[:n_check]
eb = Ebay()


def tot(it):
    sh = ((it.get("shippingOptions") or [{}])[0].get("shippingCost") or {}).get("value")
    return float((it.get("price") or {}).get("value") or 0) + float(sh or 0)


for c in todo:
    if browse_stopped():
        out["止めた"] = "Browse の回数上限"
        break
    k = mkey(c["model"])
    try:
        its = eb.browse("%s %s" % (c["maker"], c["model"]), "buyingOptions:{FIXED_PRICE}", limit=50)
    except EbayError as e:
        out["足さない"].append({"型番": c["model"], "理由": "Browse のエラー " + err_text(e)[:80]})
        continue
    out["確かめた"] += 1
    body = [it for it in its if k in mkey(it.get("title")) and not (JUNK.search(it.get("title") or "") or ACC.search(it.get("title") or "") or BOOK.search(it.get("title") or ""))
            and not judge.RULE_OUT.search(it.get("title") or "")]
    ps = sorted(tot(it) for it in body if tot(it) > 0)
    med = statistics.median(ps) if ps else 0
    checked[k] = {"t": time.time(), "件数": len(body), "真ん中": med}
    row = {"maker": c["maker"].title() if c["maker"].isupper() and len(c["maker"]) > 4 else c["maker"], "model": c["model"], "n": len(body), "med": round(med, 2),
           "例": c["例"], "cond": "中古", "足した日時": jst(), "なぜ": "仕入れ先で見た（%s）・eBay 即決%d件・真ん中 $%.0f" % ("・".join("%s%d" % kv for kv in c["仕入れ先"].most_common()), len(body), med),
           "仕入れ値の真ん中_円": int(statistics.median(c["値段_円"]))}
    if med > MAX_USD:
        out["足さない"].append({"型番": "%s %s" % (c["maker"], c["model"]), "理由": "真ん中 $%.0f が出さない値段の上限 $%.0f を超える" % (med, MAX_USD)})
    elif len(body) >= min_n and med >= min_med:
        if len(out["足す"]) < cap:
            out["足す"].append(row)
    else:
        out["足さない"].append({"型番": "%s %s" % (c["maker"], c["model"]), "理由": "eBay の本体が%d件・真ん中 $%.0f" % (len(body), med)})
    time.sleep(0.3)
out["外した"] = dict(out["外した"])
if live and out["足す"]:
    save_json(ADD_P, add + out["足す"])
    pp = os.path.join(ROOT, "data", "店の地引網", "先に見る.json")   # 足した型番は、店の地引網が次の回に先頭で見る
    save_json(pp, list(dict.fromkeys(load_json(pp, []) + [a["model"] for a in out["足す"]])))
if live:   # ドライランでは「見た」にしない（本番でもう一度確かめて足す）
    save_json(os.path.join(ROOT, "data", "型番リスト", "仕入れ先から足す_見た型番.json"), checked)
save_json(OUT_P, out)
lines = ["%s %s（$%.0f・eBay %d件・%s）" % (a["maker"], a["model"], a["med"], a["n"], a["なぜ"].split("（")[1].split("）")[0]) for a in out["足す"][:25]]
notify("【仕入れ先から型番を足す】%s %s：仕入れ先で見た品 %d・リストに無い型番 %d・eBay で確かめた %d・%s %d型番\n%s" % (
    jst(), "本番" if live else "ドライラン（まだ足していない）", out["見た品"], out["候補の型番"], out["確かめた"], "足した" if live else "足す予定", len(out["足す"]), "\n".join(lines)))
print("本番" if live else "ドライラン", {k: out[k] for k in ("見た品", "候補の型番", "確かめた")}, "足す", len(out["足す"]), out["外した"])
