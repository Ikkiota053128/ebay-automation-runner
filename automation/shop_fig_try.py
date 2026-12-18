"""楽天市場・Yahoo!ショッピングでフィギュアを探す（12/17 16:27 オーナー「試して」→ 16:46「はい、いれて！」）
OUT=フィギュア のときは data/フィギュア/候補_店.json に入れ、ふだんのフィギュアの判定（figure_judge）が判定して出す。
売れた検索語（data/フィギュア/売れた検索語.json・26章）だけで、公式の API で検索し、1語・1店の種類につき安い順に2品を
data/店の試し/候補.json に入れる。判定は figure_judge.py を TRY_DIR=店の試し で動かす（いつもドライラン）。"""
import os, re, sys, time, json
sys.path.insert(0, os.path.dirname(__file__))
from common import ROOT, load_json, save_json
from shop_sweep import rakuten, yahoo, bad_shop
# 出さない品の言葉はフィギュアの地引網（figure_sweep.py）と同じ
NG = re.compile(r"非公式|互換|海外版|海外製|中国製|ノーブランド|模造|コピー|レプリカ|リペイント|改造|カスタム|ガレージキット|ガレキ|同人|手作り|ハンドメイド|"
                r"自作|R-?18|18禁|成人向|アダルト|キャストオフ|エロ|ジャンク|破損|欠品|欠損|折れ|難あり|訳あり|まとめ売り|まとめ|セット売り|詰め合わせ|"
                r"\d+体セット|\d+点セット|\d+種セット|\d+種類|セット|大量|空箱|箱のみ|台座のみ|パーツのみ|部品", re.I)

OUT = os.environ.get("OUT", "店の試し")
D = os.path.join(ROOT, "data", OUT)
QF = os.path.join(D, "候補.json" if OUT == "店の試し" else "候補_店.json")
os.makedirs(D, exist_ok=True)


def main():
    sw = (load_json(os.path.join(ROOT, "data", "フィギュア", "売れた検索語.json"), {}) or {}).get("語") or []
    rest = set(((load_json(os.path.join(ROOT, "data", "フィギュア", "休ませる言葉.json"), {}) or {}).get("休み") or {}).keys())
    sw = sw + [w for w in ((load_json(os.path.join(ROOT, "data", "フィギュア", "売れた語から作った語.json"), {}) or {}).get("語") or []) if w not in sw]   # 12/18 21:37
    sw = [w for w in sw if w not in rest]
    from common import timetable
    if OUT != "店の試し" and not (timetable("フィギュアの地引網") or {}).get("売れた語だけ", True):
        # 12/17 17:45 オーナー「教科書通に戻して」：売れた語のあとに、ふだんの検索語（休ませた言葉は外す）も探す
        bw = load_json(os.path.join(ROOT, "data", "フィギュア", "検索語.json"), []) or []
        bw = bw.get("語", []) if isinstance(bw, dict) else bw
        sw = sw + [w for w in bw if w not in rest and w not in sw]
    rk = {"id": os.environ.get("RAKUTEN_APP_ID", "").strip(), "access": os.environ.get("RAKUTEN_ACCESS_KEY", "").strip(),
          "relay": os.environ.get("RAKUTEN_RELAY_URL", "").strip(), "relay_token": os.environ.get("RAKUTEN_RELAY_TOKEN", "").strip()}
    ya = os.environ.get("YAHOO_CLIENT_ID", "").strip()
    from judge_list import more_photos
    done = load_json(os.path.join(D, "判定済み.json"), {}) or {}
    old = [c for c in (load_json(QF, []) or []) if c.get("id") not in done and time.time() - c.get("t", 0) < 3 * 86400]
    out, seen = old, {c["id"] for c in old} | set(done)
    st = {"語": len(sw), "この回に見た語": 0, "楽天": {"見た": 0, "選んだ": 0, "エラー": 0}, "Yahoo!ショッピング": {"見た": 0, "選んだ": 0, "エラー": 0}}
    # 12/17 17:20：1回目は写真集めで45分を超えた（集めた品が保存されずに消えた）。1回は11分まで・語ごとに保存・次の回は続きの語から
    stp = os.path.join(D, "状態_店.json")
    pos = int((load_json(stp, {}) or {}).get("次", 0)) if OUT != "店の試し" else 0
    t0, lim = time.time(), float(os.environ.get("TIME_MIN", "11")) * 60
    order = sw[pos % max(1, len(sw)):] + sw[:pos % max(1, len(sw))]
    nd = 0
    for w in order:
        if OUT != "店の試し" and time.time() - t0 > lim:
            break
        nd += 1
        m = {"maker": "", "model": w, "cap": 0}
        for src, fn, key in (("楽天", rakuten, rk), ("Yahoo!ショッピング", yahoo, ya)):
            try:
                code, items = fn(m, key)
            except Exception as e:
                st[src]["エラー"] += 1; print(src, w, "エラー", str(e)[:150]); continue
            if code and code != 200:
                st[src]["エラー"] += 1; print(src, w, "コード", code); continue
            st[src]["見た"] += len(items)
            ok = [it for it in items if it["price"] >= 3000 and not NG.search(it["title"]) and not bad_shop(it["url"]) and it["id"] not in seen]
            ok.sort(key=lambda it: it["price"] + it.get("dom", 0))
            n = 0
            for it in ok:
                if n >= 2:
                    break
                seen.add(it["id"])
                c = {"id": it["id"], "url": it["url"], "title": it["title"][:200], "price": it["price"] + it.get("dom", 0),
                     "photos": it["photos"], "説明": "", "src": src, "検索語": w, "t": time.time()}
                try:   # 写真は商品ページ（Yahoo!）・楽天API から全部集める。3枚未満の品は選ばない（フィギュアの地引網と同じ）
                    c["photos"] = more_photos(c) or c["photos"]
                except Exception:
                    pass
                if len(c["photos"]) < 3:
                    st[src].setdefault("写真が足りない", 0); st[src]["写真が足りない"] += 1
                    continue
                out.append(c); n += 1
                st[src]["選んだ"] += 1
            time.sleep(1.1)
        if OUT != "店の試し":
            save_json(QF, out[-1500:])
            save_json(stp, {"次": (pos + nd) % max(1, len(sw)), "時刻": time.strftime("%Y-%m-%d %H:%M")})
    st["この回に見た語"] = nd
    save_json(QF, out[-1500:])
    save_json(os.path.join(D, "検索の結果_店.json" if OUT != "店の試し" else "検索の結果.json"), st)
    print(json.dumps(st, ensure_ascii=False))


if __name__ == "__main__":
    main()
