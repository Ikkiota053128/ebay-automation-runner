"""AI で項目を埋める（12/13 17:59 オーナー「いれたい！」＝自動出品のときも ChatGPT で調べるのを機械化。お金をかけない）。
ChatGPT は使えない（規約・ログイン・API はお金がかかる）ので、Google の Gemini の無料の枠を使う。
- 出したばかりの品（出品日が今日か昨日・出品中）に、管理画面の AI編集と同じ文（オーナーが渡した指示書のテンプレート）と写真1枚を送り、
  返ってきた「項目名: 値」の行のうち、空いている欄（無い欄・Does not apply の欄）にだけ入れる。本当の値で入っている欄は変えない。
- 選ぶだけの欄（SELECTION_ONLY）は、eBay の候補の値に入っているときだけ入れる。状態（Condition）は入れない。
- 手で直した品（data/判定/手で直した.json）は触らない。1回の件数は 時刻表 AIで項目を埋める → 件数。
- 本番 false の間は、入れる案を data/判定/AIで埋める.json に書くだけ（オーナーが見てから本番）。
- 鍵（GEMINI_API_KEY）が無い・無料の枠の上限（429）に当たったときは、何もせずに終わる（出品は止めない）。お金の登録をしていないので請求は来ない。
- 送るのは品の情報と写真だけ。買い手の情報は送らない。鍵はログに出さない。"""
import base64, datetime as dt, glob, json, os, re, sys, time, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, notify, write_run, mark_started, read_ledger, timetable
from listing_edit import save_specs

NAME = "AIで項目を埋める"
CFG_P = os.path.join(ROOT, "data", "判定", "AIで埋める.json")
HAND = os.path.join(ROOT, "data", "判定", "手で直した.json")
CACHE = os.path.join(ROOT, "data", "判定", "カテゴリの項目の写し.json")
EXTRA = ["Type", "Material", "Color", "Pattern", "Theme", "Style", "Shape", "Glaze", "Technique", "Era", "Time Period Manufactured",
         "Number of Items in Set", "Item Diameter", "Item Height", "Item Length", "Item Width", "Capacity", "Features", "Signed", "Maker",
         "Artist", "Handmade", "Hand Painted", "Vintage", "Original/Reproduction", "Original Box", "Occasion", "Country of Origin",
         "Region of Origin", "Brand", "Model", "MPN", "Series", "Lens Mount", "Focal Length", "Maximum Aperture", "Megapixels",
         "Optical Zoom", "Screen Size", "Connectivity", "Battery Type", "Movement", "Display", "Case Material", "Case Size",
         "Band Material", "Water Resistance", "Department"]
SKIP = []
NA = re.compile(r"(?i)^(does not apply|not applicable|n/?a|na|unknown|not specified|none|-|不明)$")


_LIVE = None


def live_models(key):
    """12/19 オーナー「Geminiが戻ってないなら普通に出品して」：Gemma の名前が変わっても使えるよう、使えるモデルの一覧を1回だけ読む（無料・読むだけ）。"""
    global _LIVE
    if _LIVE is not None:
        return _LIVE
    _LIVE = []
    try:
        url = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=200"
        with urllib.request.urlopen(urllib.request.Request(url, headers={"x-goog-api-key": key}), timeout=30) as r:
            d = json.loads(r.read().decode())
        _LIVE = [x["name"].split("/")[-1] for x in d.get("models", []) if "generateContent" in (x.get("supportedGenerationMethods") or [])]
        print("使えるモデル：", _LIVE)
    except Exception as e:
        print("モデルの一覧が読めない：", e)
    return _LIVE


def _fix_models(models, key):
    if not any(str(m).startswith("gemma") for m in models):
        return models
    live = live_models(key)
    if not live:
        return models
    def size(n):
        m = re.search(r"(\d+)b", n)
        return int(m.group(1)) if m else 0
    gem = sorted([x for x in live if x.startswith("gemma") and "-it" in x and "embed" not in x and "e2b" not in x and "e4b" not in x],
                 key=lambda n: (-size(n), n))
    out = []
    # 12/19 11:24 オーナー「普通の出品して」：上限に当たった Gemini のほかに、無料で使える別の Gemini（flash の別の版）があれば Gemma より先に使う
    extra = [x for x in live if x.startswith("gemini") and "flash" in x and not re.search(r"image|tts|audio|live|embed|preview-0[0-5]|thinking", x)]
    for m in models:
        if str(m).startswith("gemma"):
            if m in live:
                out.append(m)
        else:
            out.append(m)
    gi = next((i for i, x in enumerate(out) if str(x).startswith("gemma")), len(out))
    for x in extra:
        if x not in out:
            out.insert(gi, x); gi += 1
    for g in gem[:3]:
        if g not in out:
            out.append(g)
    return out


def gemini(prompt, img, mime, models, parts=None):
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        raise RuntimeError("鍵なし")
    models = _fix_models(list(models), key)
    parts = parts or [{"text": prompt}]
    if img and len(parts) == 1:
        parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(img).decode()}})
    body = json.dumps({"contents": [{"parts": parts}], "generationConfig": {"temperature": 0.2}}).encode()
    last = ""
    _st = load_json(os.path.join(ROOT, "data", "停止", "gemini.json"), {})
    _used = {k: v for k, v in (_st.get("使い切り") or {}).items() if v > time.time()}
    for m in [x for x in models if x not in _used] or models:
      for tries in range(3):   # 503・500（Gemini が混んでいる）は少し待って3回まで
          req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % m, data=body,
                                       headers={"Content-Type": "application/json", "x-goog-api-key": key})
          try:
              with urllib.request.urlopen(req, timeout=240 if str(m).startswith("gemma") else 90) as r:
                  d = json.loads(r.read().decode())
              return "".join(p.get("text", "") for p in ((d.get("candidates") or [{}])[0].get("content") or {}).get("parts", [])), m
          except urllib.error.HTTPError as e:
              raw = e.read().decode("utf-8", "ignore")
              last = "%s %s" % (e.code, raw[:200])
              if e.code == 429:
                  # 12/13 18:34 オーナー「確認して」：1分の上限か1日の上限かを、Gemini の返事（quotaId・retryDelay）で見分けて残す
                  qid, delay = "", 0
                  try:
                      for dd in (json.loads(raw).get("error") or {}).get("details") or []:
                          for v in dd.get("violations") or []:
                              qid = qid or v.get("quotaId", "")
                          if dd.get("retryDelay"):
                              delay = float(str(dd["retryDelay"]).rstrip("s") or 0)
                  except Exception:
                      pass
                  rec = load_json(os.path.join(ROOT, "data", "停止", "gemini.json"), {"記録": []})
                  rec["記録"] = (rec.get("記録", []) + [{"時刻": jst(), "モデル": m, "quotaId": qid, "待つ_秒": delay}])[-50:]
                  rec["最後"] = rec["記録"][-1]
                  save_json(os.path.join(ROOT, "data", "停止", "gemini.json"), rec)
                  print("Gemini 429：", qid, delay)
                  if "PerDay" not in qid and delay and delay <= 70 and tries < 2:
                      time.sleep(delay + 2)   # 1分の上限なら待ってからもう一度
                      continue
                  if "PerDay" in qid:
                      rec.setdefault("使い切り", {})[m] = time.time() + (delay or 3600)
                      save_json(os.path.join(ROOT, "data", "停止", "gemini.json"), rec)
                      break   # このモデルの1日の上限 → 戻るまで使わず、次のモデルを試す
                  raise RuntimeError("無料の枠の上限（429・%s）" % (qid or "種類が分からない"))
              if e.code in (500, 502, 503, 504):
                  time.sleep(10 * (tries + 1))
                  continue
              if e.code in (404, 400) and "model" in last.lower():
                  break   # そのモデルが無い → 次のモデル
              raise RuntimeError(last)
    raise RuntimeError("使えるモデルが無い：" + last)


def parse(txt):
    out = []
    for l in str(txt).splitlines():
        l = re.sub(r"^\s*([-*・•]|\d+[.)])\s*", "", l.replace("**", "")).strip()
        m = re.match(r"^([^:：]{2,65})[:：]\s*(.+)$", l)
        if not m:
            continue
        k, v = m.group(1).strip(), re.sub(r"[\\¥\s]+$", "", m.group(2)).strip()
        if not v or NA.match(v) or re.fullmatch(r"(?i)condition|item condition|状態", k):
            continue
        out.append((k, [x.strip()[:65] for x in v.split("|") if x.strip() and not NA.match(x.strip())][:30]))
    return [(k, v) for k, v in out if v]


def main():
    mark_started(NAME)
    tt = timetable(NAME) or {}
    cfg = load_json(CFG_P, {"本番": False, "済み": {}, "案": {}})
    cfg.setdefault("済み", {}); cfg.setdefault("案", {})
    if not os.environ.get("GEMINI_API_KEY"):
        print("GEMINI_API_KEY が無いので何もしない")
        write_run(NAME, True, 0, 0)
        return 0
    # 12/18 12:08 オーナー「両方やって」：Gemini の無料の枠をフィギュアの判定に回すため、項目の埋めは夜中（時刻表 動かす時間_JST の時の間）だけ動かす
    win = tt.get("動かす時間_JST")
    if win and os.environ.get("AI_FILL_ANYTIME") != "1":
        from datetime import datetime
        from zoneinfo import ZoneInfo
        h = datetime.now(ZoneInfo("Asia/Tokyo")).hour
        if not (int(win[0]) <= h < int(win[1])):
            print("動かす時間（日本時間 %s〜%s時）の外なので何もしない" % (win[0], win[1]))
            write_run(NAME, True, 0, 0)
            return 0
    n_max = int(tt.get("件数", 5))
    days = int(tt.get("出品から_日", 1))
    models = tt.get("モデル") or ["gemini-2.5-flash", "gemini-flash-latest", "gemini-2.0-flash"]
    global SKIP
    SKIP = tt.get("入れない項目") or [r"box", r"packag", r"paper", r"manual", r"booklet", r"warranty", r"certificate", r"^features?$",
                                     r"^item (width|height|length|depth|weight)$"]
    hand = load_json(HAND, {})
    today = (dt.datetime.utcnow() + dt.timedelta(hours=9)).date()
    # 12/13 18:12 オーナー「今後出品した商品、過去に出品した商品もなおして！」：出品中の全部の品（新しく出した品 → 売れそう50選 → ほかの品の順）
    hot = {x.get("SKU") for x in (load_json(os.path.join(ROOT, "data", "判定", "売れそう.json"), {}) or {}).get("上位", [])}
    rows = []
    for r in read_ledger():
        if r.get("状態") != "出品中" or not r.get("offerId") or r["SKU"] in hand or r["SKU"] in cfg["済み"] or r["SKU"].startswith("STK-") or (not cfg.get("本番") and r["SKU"] in cfg.get("案", {})):
            continue
        try:
            d = dt.date.fromisoformat((r.get("出品日") or "")[:10].replace("/", "-"))
            age = (today - d).days
        except ValueError:
            age = 9999
        if age <= days or tt.get("過去の品も"):
            rows.append((0 if age <= days else (1 if r["SKU"] in hot else 2), -min(age, 9999) if age > days else 0, r))
    # 12/13 18:53 オーナー「明日から見て約200品なおして！」：1日（日本時間）に直す数の上限（時刻表 AIで項目を埋める → 1日の上限）
    day = jst()[:10]
    if (cfg.get("今日") or {}).get("日") != day:
        cfg["今日"] = {"日": day, "数": 0}
    left = int(tt.get("1日の上限", 200)) - cfg["今日"]["数"]
    rows = [r for _, _, r in sorted(rows, key=lambda x: (x[0], x[1]))][:max(0, min(n_max, left))]
    if not rows:
        print("新しく出した品なし")
        save_json(CFG_P, cfg)
        write_run(NAME, True, 0, 0)
        return 0
    eb = Ebay()
    cache = load_json(CACHE, {"項目": {}, "名前": {}, "t": 0})
    if cache.get("t", 0) < time.time() - 7 * 86400:
        cache = {"項目": {}, "名前": {}, "t": time.time()}
    desc = {}
    for f in glob.glob(os.path.join(ROOT, "data", "判定", "仕入れ先の説明_*.json")):
        for k, v in (load_json(f, {}) or {}).items():
            if isinstance(v, dict) and v.get("説明"):
                desc[k] = v["説明"]
    jpname = {}
    urls = {r.get("仕入元URL"): r["SKU"] for r in rows if r.get("仕入元URL")}
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "判定", "記録", "*.json")))[::-1][:300]:
        if not urls:
            break
        d = load_json(f, [])
        for x in (d if isinstance(d, list) else d.get("結果", [])):
            if x.get("url") in urls and x.get("仕入元の商品名"):
                jpname[urls.pop(x["url"])] = x["仕入元の商品名"]
    msgs, errs, n_done = [], 0, 0
    # 12/13 18:43 オーナー「まとめて聞く」：1回の呼び出しで何品もまとめて聞く（無料の枠は呼び出しの回数で数えるため）。品ごとに「### SKU」で答えさせる
    B = max(1, int(tt.get("まとめて聞く_品", 5)))
    ctxs = []
    for r in rows:
        sku = r["SKU"]
        try:
            it = eb.inventory_item(sku)
            p = it.get("product") or {}
            offs = [o for o in eb.offers_of(sku) if o.get("offerId") == r.get("offerId")]
            cid = (offs[0].get("categoryId") if offs else "") or ""
            if cid and cid not in cache["項目"]:
                _, a = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_item_aspects_for_category?category_id=" + cid)
                cache["項目"][cid] = [{"n": x["localizedAspectName"], "sel": (x.get("aspectConstraint") or {}).get("aspectMode") == "SELECTION_ONLY",
                                      "v": [y.get("localizedValue") for y in (x.get("aspectValues") or [])]} for x in (a or {}).get("aspects") or []]
                try:
                    _, s2 = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_category_subtree?category_id=" + cid)
                    cache["名前"][cid] = (((s2 or {}).get("categorySubtreeNode") or {}).get("category") or {}).get("categoryName", "")
                except EbayError:
                    pass
            cat = {x["n"]: x for x in cache["項目"].get(cid, [])}
            asp = dict(p.get("aspects") or {})
            names = list(dict.fromkeys(list(asp) + list(cat) + EXTRA))[:70]
            photo = (p.get("imageUrls") or [None])[0]
            img, mime = None, "image/jpeg"
            if photo:
                try:
                    with urllib.request.urlopen(urllib.request.Request(photo, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as resp:
                        img = resp.read()
                        mime = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0]
                    if not mime.startswith("image/"):
                        img = None
                    elif img:
                        # 12/13 19:03 オーナー「最大限まであげて」：1回に多く送れるよう、写真を長い辺1024ピクセルに縮める
                        try:
                            from PIL import Image
                            import io
                            im = Image.open(io.BytesIO(img)).convert("RGB")
                            im.thumbnail((1024, 1024))
                            bo = io.BytesIO(); im.save(bo, "JPEG", quality=85)
                            img, mime = bo.getvalue(), "image/jpeg"
                        except Exception:
                            if len(img) > 1_500_000:
                                img = None
                except Exception:
                    img = None
            info = ("出品タイトル: %s\n仕入れ先(日本語)の商品名: %s\n仕入れ先(日本語)の説明: %s\nカテゴリ: %s\n"
                    "使う項目名(この中から合うものを使い、ほかにこの品に合う eBay の項目があれば足してよい): %s") % (
                p.get("title", ""), jpname.get(sku, "(なし)"), re.sub(r"\s+", " ", desc.get(sku, "") or "(なし)")[:700],
                cache["名前"].get(cid, cid or "(不明)"), ", ".join(names))
            ctxs.append({"sku": sku, "asp": asp, "cat": cat, "img": img, "mime": mime, "info": info, "title": p.get("title", "")})
        except EbayError as e:
            errs += 1
            msgs.append("✗ %s：%s" % (sku, err_text(e)[:200]))
    head = ("eBay(米国)に出品する日本の品が %d 品あります。品ごとに、次の情報と添付の写真から、eBay の Item specifics をできるだけ多く(15〜25行が目安)英語で書いてください。\n"
            "写真ではっきり見えること(色・柄・形・釉薬・素材・銘や印・付属品など)も使ってください。写真は品ごとに「品の写真: SKU」のすぐあとに付けてあります。ほかの品の写真と混ぜないでください。\n"
            "大きさ・数(例: 6客 → Number of Items in Set: 6、サイズ6.5cm → Item Diameter: 6.5 cm)、\n"
            "作り(例: 天目 → Glaze: Tenmoku、窯変 → Technique: Yohen / Kiln Transformation)も読み取ってください。\n"
            "ルール: 品ごとに、まず「### SKU」の行を書き、その下に1行に1つ「項目名: 値」の形だけで答える(説明や前置きは書かない)。\n"
            "情報や写真から分からない項目・推測になる項目は書かない(うその値を書かない)。値は英語。値がいくつもあるときは「 | 」で区切る。\n")
    stop = False
    for i in range(0, len(ctxs), B):
        grp = ctxs[i:i + B]
        parts = [{"text": head % len(grp)}]
        for c in grp:
            parts.append({"text": "\n### %s\n%s\n" % (c["sku"], c["info"])})
            if c["img"]:
                parts.append({"text": "品の写真: %s" % c["sku"]})
                parts.append({"inline_data": {"mime_type": c["mime"], "data": base64.b64encode(c["img"]).decode()}})
        try:
            ans, model = gemini("", None, "", models, parts=parts)
        except RuntimeError as e:
            msgs.append("止めた：%s" % e)
            print("Gemini：", e)
            break
        secs, cur_s = {}, None
        for line in ans.splitlines():
            m = re.match(r"^\s*(?:#+\s*)?(?:\*\*)?\s*(?:SKU[:：]?\s*)?([A-Z]{2,4}-\d{4,7})\s*(?:\*\*)?\s*:?\s*$", line)
            if m:
                cur_s = m.group(1); secs[cur_s] = []
            elif cur_s:
                secs[cur_s].append(line)
        for c in grp:
            sku, cat, asp = c["sku"], c["cat"], c["asp"]
            if sku not in secs:
                msgs.append("・%s：答えに無かった（次の回にもう一度）" % sku)
                continue
            # 12/13 19:06 オーナー「はい、おねがいします」：ほかの品と取りちがえていないかの自動の点検
            # ブランドが今のタイトルの頭と合わない、型番（Model・MPN・Reference Number）がタイトルに無い答えは、その品ぶん使わない
            ans = parse("\n".join(secs[sku]))
            nt = re.sub(r"[^a-z0-9]", "", c["title"].lower())
            tw0 = (c["title"].split() or [""])[0].lower()
            bad = []
            # 12/15 09:30：今の出品の Brand（フィギュアは Nendoroid などの名前がタイトルの頭で、メーカー名がタイトルに無い）と同じなら取りちがえではない
            cur_b = {re.sub(r"[^a-z0-9]", "", str(x).lower()) for x in (c["asp"].get("Brand") or [])}
            for k, vs in ans:
                kl = k.lower()
                for v in vs:
                    vn = re.sub(r"[^a-z0-9]", "", v.lower())
                    if kl == "brand" and vn and tw0 and vn not in nt and re.sub(r"[^a-z0-9]", "", tw0) not in vn and not any(vn in b or b in vn for b in cur_b if b):
                        bad.append("Brand=%s" % v)
                    # 12/14 19:31 オーナー「はい」：型番は、数字を含むいちばん長いことば（AW130・2500S など）がタイトルにあれば同じ品とみなす
                    _tk = sorted((re.sub(r"[^a-z0-9]", "", t.lower()) for t in re.split(r"[\s/]+", v) if re.search(r"\d", t)), key=len, reverse=True)
                    if kl in ("model", "mpn", "reference number", "manufacturer part number") and re.search(r"\d", v) \
                            and len(vn) >= 3 and vn not in nt and not (_tk and len(_tk[0]) >= 3 and _tk[0] in nt) and not NA.match(v):
                        bad.append("%s=%s" % (k, v))
            if bad:
                cfg["済み"][sku] = {"時刻": jst(), "モデル": model, "足した": [], "取りちがえの疑い": bad[:4]}
                msgs.append("⚠ %s：取りちがえの疑いで入れなかった（%s）" % (sku, "・".join(bad[:3])))
                n_done += 1
                continue
            try:
                add = {}
                for k, vs in ans:
                    k2 = next((x for x in list(cat) + list(asp) if x.lower() == k.lower()), k)
                    if any(re.search(x, k2, re.I) for x in SKIP):
                        continue   # 12/13 18:07：箱・保証書・説明書・機能・大きさは Gemini から入れない
                    cur = asp.get(k2) or []
                    if cur and not all(NA.match(str(x)) for x in cur):
                        continue   # 本当の値が入っている欄は変えない
                    vs = [v for v in vs if "limited edition" not in v.lower()]
                    if k2 in cat and cat[k2]["sel"]:
                        allowed = {str(a).lower(): a for a in cat[k2]["v"]}
                        vs = [allowed[v.lower()] for v in vs if v.lower() in allowed]
                    if vs and k2 not in add:
                        add[k2] = vs
                add = dict(list(add.items())[:25])
                if not cfg.get("本番"):
                    cfg["案"][sku] = {"時刻": jst(), "モデル": model, "足す": add}
                    msgs.append("案 %s：%d項目（%s）" % (sku, len(add), "・".join(list(add)[:8])))
                    n_done += 1
                    continue
                if add:
                    new = dict(asp)
                    new.update(add)
                    chk, dropped = save_specs(eb, sku, "", new)
                    got = [k for k in add if (chk.get("aspects") or {}).get(k)]
                    cfg["済み"][sku] = {"時刻": jst(), "モデル": model, "まとめて": len(grp), "足した": got, "受け取られなかった": dropped}
                    msgs.append("✓ %s：%d項目を足した%s" % (sku, len(got), ("（受け取られなかった：%s）" % "・".join(dropped)) if dropped else ""))
                else:
                    cfg["済み"][sku] = {"時刻": jst(), "モデル": model, "足した": []}
                    msgs.append("・%s：足せる項目なし" % sku)
                n_done += 1
                cfg["今日"]["数"] += 1
            except EbayError as e:
                errs += 1
                msgs.append("✗ %s：%s" % (sku, err_text(e)[:200]))
                f = cfg.setdefault("失敗", {})
                f[sku] = f.get(sku, 0) + 1
                if f[sku] >= 2:   # 10章4
                    cfg["済み"][sku] = {"時刻": jst(), "失敗": err_text(e)[:300]}
                    msgs.append("⚠ %s：2回続けて失敗したので止めた（eBay の必ず要る欄が空いている品など・管理画面の 📝 編集で直せます）" % sku)
        time.sleep(float(tt.get("間_秒", 5)))
    save_json(CACHE, cache)
    save_json(CFG_P, cfg)
    print("\n".join(msgs))
    if msgs:
        notify("【AIで項目を埋める%s】%s\n%s" % ("" if cfg.get("本番") else "（ドライラン）", jst(), "\n".join(msgs[:20])))
    write_run(NAME, errs == 0, n_done, errs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
