"""楽天市場・Yahoo!ショッピングでフィギュアを探す試し（12/17 16:27 オーナー「試して」・読むだけ・出品しない）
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

D = os.path.join(ROOT, "data", "店の試し")
os.makedirs(D, exist_ok=True)


def main():
    sw = (load_json(os.path.join(ROOT, "data", "フィギュア", "売れた検索語.json"), {}) or {}).get("語") or []
    rest = set(((load_json(os.path.join(ROOT, "data", "フィギュア", "休ませる言葉.json"), {}) or {}).get("休み") or {}).keys())
    sw = [w for w in sw if w not in rest]
    rk = {"id": os.environ.get("RAKUTEN_APP_ID", "").strip(), "access": os.environ.get("RAKUTEN_ACCESS_KEY", "").strip(),
          "relay": os.environ.get("RAKUTEN_RELAY_URL", "").strip(), "relay_token": os.environ.get("RAKUTEN_RELAY_TOKEN", "").strip()}
    ya = os.environ.get("YAHOO_CLIENT_ID", "").strip()
    out, seen = [], set()
    st = {"語": len(sw), "楽天": {"見た": 0, "選んだ": 0, "エラー": 0}, "Yahoo!ショッピング": {"見た": 0, "選んだ": 0, "エラー": 0}}
    for w in sw:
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
            for it in ok[:2]:
                seen.add(it["id"])
                out.append({"id": it["id"], "url": it["url"], "title": it["title"][:200], "price": it["price"] + it.get("dom", 0),
                            "photos": it["photos"], "説明": "", "src": src, "検索語": w, "t": time.time()})
                st[src]["選んだ"] += 1
            time.sleep(1.1)
    save_json(os.path.join(D, "候補.json"), out)
    save_json(os.path.join(D, "検索の結果.json"), st)
    print(json.dumps(st, ensure_ascii=False))


if __name__ == "__main__":
    main()
