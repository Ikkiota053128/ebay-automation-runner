"""お手本セラーからフィギュアの検索語を足す（教科書 第3章「キーワードリストは育つもの」④）
12/17 17:49 オーナー「教科書通リにして！」→「お手本セラーから（おすすめ）」

1. data/フィギュア/お手本セラー.json のセラーの出品中のフィギュアを Browse で読む（画面は開かない・読むだけ）
2. 無料の Gemini で、英語のタイトルをメルカリで探す日本語の言葉（シリーズ＋作品/キャラクター＋賞など）と英語の検索の言葉にする
3. eBay で即決の出品が3件以上ある言葉だけ（Browse の件数）、まだ無い言葉を data/フィギュア/検索語.json に足す
4. 足した言葉も、ほかの言葉と同じく word_rest が出品の結果で休ませる／戻す
本番 false の間は足さずに案を data/判定/お手本セラーの言葉.json に書くだけ（ドライラン）。"""
import json, os, re, sys, time, urllib.parse
sys.path.insert(0, os.path.dirname(__file__))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, notify, browse_stopped, num
from ai_fill import gemini

D = os.path.join(ROOT, "data", "フィギュア")
CFG = os.path.join(D, "お手本セラー.json")
OUTP = os.path.join(ROOT, "data", "判定", "お手本セラーの言葉.json")
MODELS = ["gemini-flash-latest", "gemini-flash-lite-latest", "gemini-3.5-flash", "gemini-3.5-flash-lite"]
FIG = re.compile(r"figure|figurine|statue|nendoroid|figma|ichiban kuji|banpresto|pop up parade|figuarts|q ?posket|scale|prize", re.I)
BAD = re.compile(r"\blot\b|\bset of\b|bundle|custom|bootleg|repaint|garage kit|resin kit|\bcard\b|keychain|acrylic|plush|poster|"
                 r"broken|damaged|junk|for parts|box only|nsfw|adult|18\+|cast ?off|pokemon card", re.I)

PROMPT = """You turn eBay titles of Japanese anime FIGURES into search phrases for Japanese flea markets (Mercari).
For each item (### <n>), answer ONE line of JSON only, in the same order, like:
### <n>
{"ok": true, "jp": "一番くじ ワンピース ロー A賞", "en": "Ichiban Kuji One Piece Law A Prize figure"}
Rules:
- "jp": 2-5 Japanese words a Japanese seller would write: product line (一番くじ, ねんどろいど, figma, S.H.Figuarts, POP UP PARADE, MASTERLISE, グランディスタ, Qposket, 1/7, 1/8 ...), series and character in Japanese, prize letter or number if given.
- "en": the same item as an English eBay search (line + series + character + prize/number + figure).
- "ok": false for sets/lots, cards, plush, keychains, custom/bootleg, adult items, or when the title is too vague to name one figure.
- Use only what the title says. Do not guess numbers or prizes.
Items:
"""


def ask(titles):
    txt, model = gemini(PROMPT + "\n".join("### %d\n%s" % (i, t[:160]) for i, t in enumerate(titles)), None, None, MODELS)
    out, cur = {}, None
    for line in (txt or "").splitlines():
        m = re.match(r"^\s*#+\s*(\d+)\s*$", line)
        if m:
            cur = int(m.group(1)); continue
        if cur is not None and line.strip().startswith("{"):
            try:
                out[cur] = json.loads(line.strip())
            except Exception:
                pass
            cur = None
    return out


def main():
    cfg = load_json(CFG, {}) or {}
    live = bool(cfg.get("本番"))
    sellers = cfg.get("セラー") or []
    cap_add = int(cfg.get("1回に足す上限", 40))
    eb = Ebay()
    if not eb.ready() or browse_stopped():
        print("eBay を読めない（鍵か回数上限）"); return 0
    have = load_json(os.path.join(D, "検索語.json"), []) or []
    have = have.get("語", []) if isinstance(have, dict) else have
    sold = (load_json(os.path.join(D, "売れた検索語.json"), {}) or {}).get("語") or []
    rest = set(((load_json(os.path.join(D, "休ませる言葉.json"), {}) or {}).get("休み") or {}).keys())
    # 12/17 18:37 オーナー「新しく見つけた言葉、新しく見つけた型番は毎日私におくって！自動で追加しないで！」：
    # 前に送った言葉は送らない（新しく見つけた言葉だけ）。足すのはオーナーが Terapeak で確かめて言ったときだけ
    sent = set(cfg.get("送った言葉") or [])
    seen_w = set(have) | set(sold) | rest | sent
    out = {"時刻": jst(), "本番": live, "セラー": {}, "案": [], "見送り": {}}

    def skip(k):
        out["見送り"][k] = out["見送り"].get(k, 0) + 1

    titles = []
    for name in sellers:
        n = 0
        for page in range(3):
            prm = {"q": "figure", "filter": "sellers:{%s},buyingOptions:{FIXED_PRICE}" % name, "limit": 200, "offset": page * 200}
            try:
                _, j = eb.call("GET", "/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode(prm), kind="app",
                               headers={"X-EBAY-C-MARKETPLACE-ID": "EBAY_US"})
            except EbayError as e:
                skip("Browse のエラー " + err_text(e)[:50]); break
            its = j.get("itemSummaries") or []
            for it in its:
                t = it.get("title") or ""
                if not FIG.search(t):
                    skip("フィギュアでない"); continue
                if BAD.search(t):
                    skip("セット・カード・非公式など"); continue
                titles.append(t); n += 1
            if len(its) < 200:
                break
        out["セラー"][name] = n
    titles = list(dict.fromkeys(titles))
    cand = {}
    for i in range(0, len(titles), 40):
        grp = titles[i:i + 40]
        try:
            ans = ask(grp)
        except Exception as e:
            print("Gemini に聞けなかった", str(e)[:150]); break
        for k, g in ans.items():
            if not g.get("ok") or not g.get("jp") or not g.get("en"):
                skip("Gemini が1つの品にできない"); continue
            jp = re.sub(r"\s+", " ", str(g["jp"])).strip()
            if jp in seen_w or jp in cand:
                skip("もうある言葉"); continue
            cand[jp] = {"言葉": jp, "英語": g["en"], "元のタイトル": grp[k] if k < len(grp) else ""}
        time.sleep(2)
    # eBay で即決が3件以上ある言葉だけ（教科書：売れる見込みのある言葉）
    for jp, c in list(cand.items()):
        if len(out["案"]) >= cap_add:
            break
        prm = {"q": c["英語"], "filter": "buyingOptions:{FIXED_PRICE}", "limit": 1}
        try:
            _, j = eb.call("GET", "/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode(prm), kind="app",
                           headers={"X-EBAY-C-MARKETPLACE-ID": "EBAY_US"})
        except EbayError as e:
            skip("Browse のエラー " + err_text(e)[:50]); continue
        tot = int(j.get("total") or 0)
        if tot < 3:
            skip("eBay の即決が3件未満"); continue
        c["eBayの即決"] = tot
        out["案"].append(c)
    live = False   # 12/17 18:37 オーナー「自動で追加しないで！」：いつも案を送るだけ
    cfg["送った言葉"] = sorted(sent | {c["言葉"] for c in out["案"]})
    save_json(CFG, cfg)
    if live and out["案"]:
        new = have + [c["言葉"] for c in out["案"]]
        save_json(os.path.join(D, "検索語.json"), new)
        cfg.setdefault("足した", []).extend({"言葉": c["言葉"], "日時": jst()} for c in out["案"])
        cfg["最後に足した"] = jst()
        save_json(CFG, cfg)
    save_json(OUTP, out)
    msg = "【新しく見つけた言葉】%s（自動では足していません）\nお手本セラー：%s\n新しい言葉 %d語。Terapeak では英語の言葉で調べてください：\n%s" % (
        jst(), "・".join("%s %d品" % kv for kv in out["セラー"].items()), len(out["案"]),
        "\n".join("%d. %s ／ %s" % (i, c["言葉"], c["英語"]) for i, c in enumerate(out["案"], 1)) or "（なし）")
    print(msg)
    print(json.dumps(out["見送り"], ensure_ascii=False))
    notify(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
