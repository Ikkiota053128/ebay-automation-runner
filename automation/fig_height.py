"""フィギュアの全高を公式ページから読む（読むだけ・12/16 11:02 オーナー「はい」）
無料の Gemini に Google 検索つきで聞き、プログラムが確かめた品だけを使う（25章⑩）：
 - 検索の出どころ（groundingChunks）に公式サイトがある
 - 高さが 8〜45cm
結果は data/判定/フィギュアの全高.json（今の送料と新しい送料を並べる・eBay と台帳は変えない）
"""
import os, sys, json, csv, re, time, urllib.request, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import judge, fig_box

ROOT = os.environ.get("LEDGER_ROOT", ".")
OFFICIAL = re.compile(r"1kuji\.com|bandaispirits|bsp-prize|banpresto|goodsmile|segaplaza|sega-prize|prize\.sega|furyu|taito|kotobukiya|megahouse|aniplex|alter-web|amiami|hlj\.com|tamashii", re.I)
MODELS = ["gemini-flash-lite-latest", "gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-flash-latest", "gemini-3.5-flash"]


def ask(name):
    key = os.environ["GEMINI_API_KEY"]
    prompt = ("Find the official product height (全高) in cm of this Japanese figure. Search the maker's official page "
              "(1kuji.com, Bandai Spirits prize, Good Smile, SEGA prize, FuRyu, Taito etc.).\nFigure: %s\n"
              "Answer only JSON: {\"height_cm\": number or null, \"page\": \"url\"}. If not sure, null." % name)
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}], "tools": [{"google_search": {}}],
                       "generationConfig": {"temperature": 0}}).encode()
    last = ""
    for m in MODELS:
        req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % m, data=body,
                                     headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                d = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            last += "[%s %s %s] " % (m, e.code, re.sub(r"\s+", " ", e.read().decode("utf-8", "ignore"))[:700])
            continue
        c = (d.get("candidates") or [{}])[0]
        txt = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", []))
        src = [(ch.get("web") or {}).get("title", "") for ch in (c.get("groundingMetadata") or {}).get("groundingChunks", [])]
        return txt, src, m
    raise RuntimeError(last)


def probe():
    """検索なしで1回だけ聞く：429 が検索つきだけかを見分ける"""
    key = os.environ["GEMINI_API_KEY"]
    body = json.dumps({"contents": [{"parts": [{"text": "Say OK"}]}]}).encode()
    for m in MODELS:
        req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % m, data=body,
                                     headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                print("検索なし", m, "OK"); return
        except urllib.error.HTTPError as e:
            print("検索なし", m, e.code)


def main():
    probe()
    n = int(os.environ.get("FH_N", "5"))
    st = json.load(open(os.path.join(ROOT, "data", "判定", "送料表.json"), encoding="utf-8"))["FedEx"]
    led = [r for r in csv.DictReader(open(os.path.join(ROOT, "台帳.csv"), encoding="utf-8"))
           if r["状態"] == "出品中" and r["SKU"].startswith("GFG-")]
    led.sort(key=lambda r: -float(r["出品時の海外送料(円)"] or 0))
    out = []
    for r in led[:n]:
        name = r["タイトル"].replace(" From Japan", "")
        row = {"SKU": r["SKU"], "タイトル": r["タイトル"], "今の送料": int(float(r["出品時の海外送料(円)"] or 0))}
        try:
            txt, src, m = ask(name)
        except Exception as e:
            row["結果"] = "読めない：%s" % str(e)[:1500]; out.append(row); print(r["SKU"], row["結果"]); continue
        mm = re.search(r"\{.*\}", txt, re.S)
        h = None
        try:
            h = (json.loads(mm.group(0)) if mm else {}).get("height_cm")
        except Exception:
            pass
        off = [s for s in src if OFFICIAL.search(s)]
        row.update(モデル=m, 全高=h, 出どころ=src[:5])
        if not (isinstance(h, (int, float)) and 8 <= h <= 45):
            row["結果"] = "使わない（高さが読めない）"
        elif not off:
            row["結果"] = "使わない（公式サイトの出どころが無い）"
        else:
            w, box, _ = fig_box.read_box("全高 約%gcm" % h)
            row.update(結果="使える", 箱=box, 重さ=w, 新しい送料=judge.ship_fedex(w, box, st))
        out.append(row)
        print(r["SKU"], row["結果"], h, row.get("今の送料"), "→", row.get("新しい送料"))
        time.sleep(4)
    json.dump({"時刻": time.strftime("%Y-%m-%d %H:%M"), "結果": out}, open(os.path.join(ROOT, "data", "判定", "フィギュアの全高.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
