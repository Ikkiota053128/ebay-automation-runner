"""売れるタイトルの改善案（12/13 18:12 オーナー「タイトルも売れるタイトルにして改善案だして！」）。
Gemini の無料の枠で、出品中の品のタイトルの案を作る。eBay は変えない（案を data/判定/タイトルの案.json に書いて知らせるだけ・直すのはオーナーが OK してから）。
21章のタイトルの決まり（オーナーが言うまで絶対に変えない）どおり：
- 形：ブランド名＋型番＋シリーズ名＋商品の種類＋特徴（項目の値）＋状態＋付属品＋From Japan、80文字ギリギリまで。
- 入れてよい言葉は本当の言葉だけ。プログラムが案の言葉を1つずつ確かめ、今のタイトル・eBay の項目の名前と値・決まった言葉（From Japan・Used など）に無い言葉が1つでもあれば、その案は使わない。
- 型番（今のタイトルの型番）と「Tested Working」（今のタイトルにあるとき）は必ず残す。Limited Edition などの決めごとAの言葉は入れない。
- 手で直した品は触らない。送るのは品の情報だけ（写真も買い手の情報も送らない）。"""
import datetime as dt, glob, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, notify, write_run, mark_started, read_ledger, timetable
from ai_fill import gemini
from listing_edit import save_specs
import title_make

NAME = "タイトルの改善案"
OUT = os.path.join(ROOT, "data", "判定", "タイトルの案.json")
HAND = os.path.join(ROOT, "data", "判定", "手で直した.json")
OK_WORDS = {"from", "japan", "used", "new", "w/", "with", "and", "for", "&", "-", "/", "tested", "working", "excellent", "very", "good",
            "near", "mint", "fair", "parts", "box", "body", "only", "lens", "camera", "watch", "men's", "women's", "mens", "womens"}
BAN = re.compile(r"(?i)limited edition|rare|l@@k|wow|brand new|mint condition|vintage rare")


def words(s):
    return [w for w in re.split(r"[\s,]+", s.lower()) if w]


def main():
    mark_started(NAME)
    tt = timetable(NAME) or {}
    if not os.environ.get("GEMINI_API_KEY"):
        print("GEMINI_API_KEY が無いので何もしない")
        write_run(NAME, True, 0, 0)
        return 0
    out = load_json(OUT, {"案": {}, "使えなかった": {}})
    out.setdefault("案", {}); out.setdefault("使えなかった", {})
    hand = load_json(HAND, {})
    hot = [x.get("SKU") for x in (load_json(os.path.join(ROOT, "data", "判定", "売れそう.json"), {}) or {}).get("上位", [])]
    live = [r for r in read_ledger() if r.get("状態") == "出品中" and r.get("offerId") and r["SKU"] not in hand and not r["SKU"].startswith("STK-")
            and r["SKU"] not in out["案"] and r["SKU"] not in out["使えなかった"]]
    # 12/13 18:53 オーナー「明日から見て約200品なおして！タイトル、アイテム詳細も全てまとめてなおして！」：
    # 本番（時刻表 タイトルの改善案 → 本番 true）では、決まりを全部通った案をそのまま eBay に入れる。1日の上限まで・項目を埋めた品を先に。
    done_t = set(load_json(os.path.join(ROOT, "data", "判定", "タイトルを直した.json"), {}) or {})
    filled = set((load_json(os.path.join(ROOT, "data", "判定", "AIで埋める.json"), {}) or {}).get("済み", {}))
    live = [r for r in live if r["SKU"] not in done_t]
    # 12/13 18:53 オーナー「今後は出品にすべてその機能をつかいたい！」：新しく出した品（項目を埋めたあと）をいちばん先に → 売れそう50選 → ほか
    live.sort(key=lambda r: (0 if r["SKU"] in filled else 1, "" if False else "".join(chr(255 - ord(c)) for c in (r.get("出品日") or "")[:10]),
                             hot.index(r["SKU"]) if r["SKU"] in hot else 999))
    day = jst()[:10]
    if (out.get("今日") or {}).get("日") != day:
        out["今日"] = {"日": day, "数": 0}
    # 12/18 12:18 オーナー「はい」：Gemini の無料の枠をフィギュアの判定に回すため、タイトルの改善案も夜中（時刻表 動かす時間_JST）だけ動かす
    win = tt.get("動かす時間_JST")
    if win and os.environ.get("AI_TITLE_ANYTIME") != "1":
        from datetime import datetime
        from zoneinfo import ZoneInfo
        h = datetime.now(ZoneInfo("Asia/Tokyo")).hour
        if not (int(win[0]) <= h < int(win[1])):
            print("動かす時間（日本時間 %s〜%s時）の外なので何もしない" % (win[0], win[1]))
            return 0

    left = int(tt.get("1日の上限", 200)) - out["今日"]["数"]
    live = live[:max(0, min(int(tt.get("件数", 20)), left))]
    models = tt.get("モデル") or ["gemini-2.5-flash", "gemini-flash-latest", "gemini-2.0-flash"]
    eb = Ebay()
    msgs, n = [], 0
    # 12/13 18:43 オーナー「まとめて聞く」：1回の呼び出しで何品もまとめて聞く（時刻表 タイトルの改善案 → まとめて聞く_品）
    B = max(1, int(tt.get("まとめて聞く_品", 20)))
    items = []
    for r in live:
        sku = r["SKU"]
        try:
            p = eb.inventory_item(sku).get("product") or {}
        except EbayError as e:
            msgs.append("✗ %s：%s" % (sku, err_text(e)[:120]))
            continue
        cur = p.get("title") or ""
        asp = {k: v for k, v in (p.get("aspects") or {}).items() if v and not re.fullmatch(r"(?i)does not apply|n/?a", str(v[0]))}
        items.append((sku, cur, asp, p.get("aspects") or {}))
    for i in range(0, len(items), B):
        grp = items[i:i + B]
        prompt = ("eBay(米国)の検索で見つけてもらいやすく、買い手が知りたいことが分かる出品タイトルを、次の %d 品それぞれに1つずつ作ってください。\n"
                  "決まり: 形は「ブランド名 型番 シリーズ名 商品の種類 特徴 状態 付属品 From Japan」。75〜80文字(80文字を超えない)。\n"
                  "使ってよい言葉は、その品の今のタイトルと品の項目の名前・値にある言葉だけ。ほかの言葉・盛った言葉(Rare・Limited など)・同じ言葉のくり返しは使わない。\n"
                  "今のタイトルの言葉は1つも消さずに、全部そのまま残し、言葉を足すだけにする（Used・New・Solar・Men's・Made in Japan なども残す）。型番は今のタイトルのとおりに書く。今のタイトルに Tested Working があれば、状態の前に必ず残す。最後は From Japan。\n"
                  "答え方: 品ごとに「### SKU」の行と、その次の行にタイトル1行だけ。ほかのことは書かない。\n") % len(grp)
        for sku, cur, asp, _full in grp:
            prompt += "\n### %s\n今のタイトル: %s\n品の項目(Item specifics): %s\n" % (sku, cur, json.dumps(asp, ensure_ascii=False)[:1200])
        try:
            ans, model = gemini(prompt, None, "", models)
        except RuntimeError as e:
            msgs.append("止めた：%s" % e)
            break
        got, cur_s = {}, None
        for line in ans.splitlines():
            m = re.match(r"^\s*(?:#+\s*)?(?:\*\*)?\s*(?:SKU[:：]?\s*)?([A-Z]{2,4}-\d{4,7})\s*(?:\*\*)?\s*:?\s*$", line)
            if m:
                cur_s = m.group(1)
            elif cur_s and line.strip() and cur_s not in got:
                got[cur_s] = line
        for sku, cur, asp, full in grp:
            if sku not in got:
                continue
            new = re.sub(r"\s+", " ", got[sku]).strip().strip('"').strip("*").strip()
            new = re.sub(r"^(?:タイトル|Title)[:：]\s*", "", new)
            why = []
            src = set(words(cur)) | OK_WORDS
            for k, v in asp.items():
                src |= set(words(k)) | {w for x in v for w in words(str(x))}
            bad = [w for w in words(new) if w not in src and w.strip("()") not in src]
            why = []
            if len(new) > 80:
                why.append("80文字を超える")
            if bad:
                why.append("根拠の無い言葉：" + " ".join(bad[:6]))
            if BAN.search(new):
                why.append("盛った言葉")
            if "tested working" in cur.lower() and "tested working" not in new.lower():
                why.append("Tested Working が消えた")
            if not new.lower().endswith("from japan"):
                why.append("From Japan で終わらない")
            mdl = [w for w in words(cur)[1:3] if re.search(r"\d", w)]
            if mdl and mdl[0] not in words(new):
                why.append("型番が変わった")
            cw = words(cur)
            dup = [w for w in set(words(new)) if words(new).count(w) > max(1, cw.count(w)) and not re.fullmatch(r"[-/&]|w/", w)]
            if dup:
                why.append("同じ言葉のくり返し：" + " ".join(dup[:4]))
            # 12/13 19:05 AIのまちがいの対策：今のタイトルの言葉は1つも消さない（足すだけ）。Used・Solar・Men's・Made in Japan などを消していた
            nw = {w.lower().strip("()") for w in words(new)}
            SYN = {"watch": ("wristwatch",), "camera": ("camcorder",)}
            lost = [w for w in cw if w.lower().strip("()") not in nw
                    and not any(x in nw for x in SYN.get(w.lower(), ()))]
            if lost:
                why.append("今の言葉が消えた：" + " ".join(lost[:6]))
            if re.search(r"(?i)\bages?\b|\bband\b|\bstrap\b", new) and not re.search(r"(?i)\bages?\b|\bband\b|\bstrap\b", cur):
                why.append("品の種類が変わる言葉（Ages・Band・Strap）")
            if re.search(r"(?i)\b1 unit\b|\bunit quantity\b", new):
                why.append("意味の無い言葉（1 Unit）")
            if len(new) <= len(cur):
                why.append("今より短い")
            rec = {"時刻": jst(), "今": cur, "今の文字数": len(cur), "案": new, "案の文字数": len(new)}
            if why:
                rec["理由"] = why
                out["使えなかった"][sku] = rec
            else:
                out["案"][sku] = rec
                if tt.get("本番"):
                    try:
                        new = title_make.no_waste(new)
                        chk, _ = save_specs(eb, sku, new, full)
                        ok = (chk.get("title") or "") == new
                        tp = os.path.join(ROOT, "data", "判定", "タイトルを直した.json")
                        td = load_json(tp, {}); td[sku] = {"時刻": jst(), "前": cur, "後": chk.get("title"), "AI": True}; save_json(tp, td)
                        rec["入れた"] = jst() if ok else ""
                        msgs.append("%s %s（%d→%d文字）%s" % ("✓" if ok else "✗", sku, len(cur), len(new), new))
                    except EbayError as e:
                        msgs.append("✗ %s：%s" % (sku, err_text(e)[:150]))
                else:
                    msgs.append("%s（%d→%d文字）\n 今：%s\n 案：%s" % (sku, len(cur), len(new), cur, new))
            n += 1
            out["今日"]["数"] += 1
        time.sleep(float(tt.get("間_秒", 5)))

    save_json(OUT, out)
    print("\n".join(msgs))
    notify("【タイトルの改善案】%s　使える案 %d／%d（%s）\n%s" % (jst(), sum(1 for m in msgs if "→" in m and not m.startswith("✗")), n, "eBay に入れた" if tt.get("本番") else "eBay はまだ変えていない", "\n".join(msgs[:15])[:1800]))
    write_run(NAME, True, n, 0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
