"""管理画面（12/13 15:58 オーナー「管理画面も作って！」）。30分おきに、データ置き場の台帳と記録から画面のデータを作り、
パスワード（GitHub の Secret DASH_PASS）で暗号にして、公開リポジトリの GitHub Pages に置く（暗号なので、パスワードを知らない人には読めない）。
暗号：PBKDF2-SHA256（20万回）で鍵を作り AES-256-GCM。ブラウザの WebCrypto で戻す。
- 4章：買い手の情報（名前・住所・注文番号・メッセージ）は入れない。台帳の SKU・品名・値段・仕入値・仕入れ先・見回りの時刻と、記録の数字だけ。
- 見るだけの画面（eBay を変えるボタンは付けない）。手で出品したい品は、画面の「出品を送る」から GitHub の Issue へ。"""
import base64, csv, datetime as dt, glob, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, jst, load_json, num, read_ledger, settings, timetable, floor_price, profit_yen, hand_only

OUT = os.environ.get("DASH_OUT", "_site")


def src_of(u):
    u = u or ""
    for k, n in (("mercari", "メルカリ"), ("fril.jp", "ラクマ"), ("paypayfleamarket", "Yahoo!フリマ"), ("auctions.yahoo", "ヤフオク"),
                 ("rakuten", "楽天"), ("shopping.yahoo", "Yahoo!ショッピング"), ("netmall.hardoff", "オフモール"), ("amazon", "Amazon")):
        if k in u:
            return n
    return "その他" if u else "（無し）"


def age_min(t):
    m = re.search(r"(\d{4})[-/](\d+)[-/](\d+)[ T](\d+):(\d+)", t or "")
    if not m:
        return None
    return round(((dt.datetime.utcnow() + dt.timedelta(hours=9)) - dt.datetime(*map(int, m.groups()))).total_seconds() / 60)


def build():
    cfg = settings()
    led = read_ledger()
    w = (load_json(os.path.join(ROOT, "data", "判定", "ウォッチ数.json"), {}) or {}).get("数", {})
    v = (load_json(os.path.join(ROOT, "data", "判定", "閲覧数_30日.json"), {}) or {}).get("数", {})
    today = jst()[:10]
    items = []
    for r in led:
        if r["SKU"].startswith("STK-"):
            continue
        st = r.get("状態") or ""
        if st not in ("出品中", "在庫ゼロ", "売れた") and (r.get("出品日") or "")[:10] < (dt.date.today() - dt.timedelta(days=14)).isoformat():
            continue
        p = num(r.get("売値(ドル)")) or 0
        try:
            fp = floor_price(r, cfg)
            py = round(profit_yen(p, r, cfg)) if p else None
        except Exception:
            fp, py = None, None
        lid = r.get("eBayの出品ID") or ""
        items.append({"sku": r["SKU"], "lid": lid, "st": st, "t": (r.get("タイトル") or "")[:90], "p": p, "fp": fp, "py": py,
                      "c": num(r.get("仕入値(円)")), "src": src_of(r.get("仕入元URL")), "u": r.get("仕入元URL") or "",
                      "chk": (r.get("最後に仕入元を確認した日時") or "")[:16], "age": age_min(r.get("最後に仕入元を確認した日時")),
                      "d": (r.get("出品日") or "")[:10], "w": w.get(lid, 0), "v": v.get(lid)})
    act = [i for i in items if i["st"] == "出品中"]
    by_src = {}
    for i in items:
        if i["st"] not in ("出品中", "在庫ゼロ"):
            continue
        s = by_src.setdefault(i["src"], {"出品中": 0, "在庫ゼロ": 0, "1時間以内": 0, "いちばん古い_分": 0})
        s[i["st"]] += 1
        if i["st"] == "出品中":
            if i["age"] is not None and i["age"] <= 60:
                s["1時間以内"] += 1
            s["いちばん古い_分"] = max(s["いちばん古い_分"], i["age"] or 0)
    runs = {}
    tt = (load_json(os.path.join(ROOT, "時刻表.json"), {}) or {}).get("プログラム", {})
    for f in glob.glob(os.path.join(ROOT, "data", "実行記録", "*.json")):
        n = os.path.basename(f)[:-5]
        if n.endswith("回ごと") or "許し" in n:
            continue
        d = load_json(f, {})
        runs[n] = {"最後": d.get("最後に動いた時刻JST"), "成功": d.get("最後に成功した時刻JST"), "件数": d.get("件数"), "エラー": d.get("エラー数"),
                   "止まり判定_時間": (tt.get(n) or {}).get("止まり判定_時間")}
    jl = sorted(glob.glob(os.path.join(ROOT, "data", "判定", "記録", "*.json")))
    reasons = {}
    for f in jl[-48:]:
        d = load_json(f, [])
        for x in (d if isinstance(d, list) else d.get("結果", [])):
            k = x.get("結論", "")
            if k in ("見送り", "エラー", "GO（後回し）"):
                why = re.sub(r"（.*", "", str(x.get("理由") or x.get("エラー") or ""))[:40]
                reasons[why] = reasons.get(why, 0) + 1
    fx = load_json(os.path.join(ROOT, "data", "為替.json"), {})
    f5 = cfg.get("値付けの式_第5章", {})
    lim = load_json(os.path.join(ROOT, "data", "停止", "出品の上限.json"), {})
    sold_rows = [i for i in items if i["st"] == "売れた"]
    return {
        "時刻": jst(), "店": cfg.get("店", {}).get("セラー名", "ihdj_81"),
        "数": {"出品中": len(act), "在庫ゼロ": sum(i["st"] == "在庫ゼロ" for i in items), "売れた（最近）": len(sold_rows),
              "今日出した": sum(i["d"] == today for i in items), "売値の合計$": round(sum(i["p"] for i in act)),
              "1時間以内に仕入れ先を確認": sum(1 for i in act if i["age"] is not None and i["age"] <= 60),
              "出品の枠の残り$": lim.get("残りの金額_ドル")},
        "仕入れ先": by_src, "品": items, "仕事": runs,
        "売れそう": (load_json(os.path.join(ROOT, "data", "判定", "売れそう.json"), {}) or {}).get("上位", []),
        "改善案": (load_json(os.path.join(ROOT, "data", "判定", "改善案.json"), {}) or {}).get("品", [])[:100],
        "見送りの理由": sorted(reasons.items(), key=lambda x: -x[1])[:15],
        "為替": {"今の値": fx.get("今の値"), "使う値": fx.get("使う値"), "時刻": fx.get("時刻"), "値付けに使う": bool(f5.get("為替は毎日読んだ値")),
               "今までの値": f5.get("為替_円per米ドル")},
        "下見": {k: v for k, v in (load_json(os.path.join(ROOT, "data", "値段の調整", "為替と上限の下見.json"), {}) or {}).items() if not isinstance(v, list)},
        "設定": {"今出す売値の上限$": (tt.get("判定と出品") or {}).get("今出す売値の上限_ドル"), "利益率の上限": f5.get("利益率の上限"),
               ".99にそろえる": bool(f5.get("値段を99にそろえる")), "基準以下の上乗せ": f5.get("基準以下の上乗せ_率"),
               "メルカリの自動出品_1日": (tt.get("判定と出品") or {}).get("メルカリの自動出品_1日")},
    }


def main():
    pw = os.environ.get("DASH_PASS", "")
    os.makedirs(OUT, exist_ok=True)
    data = json.dumps(build(), ensure_ascii=False).encode()
    tpl = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dash_template.html"), encoding="utf-8").read()
    if not pw:
        print("DASH_PASS が無いので、画面は作らない（GitHub の Secret にパスワードを入れてください）")
        return 0
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=200000).derive(pw.encode())
    ct = AESGCM(key).encrypt(iv, data, None)
    blob = {"s": base64.b64encode(salt).decode(), "i": base64.b64encode(iv).decode(), "c": base64.b64encode(ct).decode()}
    open(os.path.join(OUT, "data.json"), "w").write(json.dumps(blob))
    open(os.path.join(OUT, "index.html"), "w", encoding="utf-8").write(tpl)
    print("画面を作った：品", data.count(b'"sku"'), "・大きさ", len(ct) // 1024, "KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
