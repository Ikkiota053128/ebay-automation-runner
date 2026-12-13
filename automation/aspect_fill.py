"""出品中の品の項目（Item specifics）を、はっきり分かる値だけ埋める（手で動かす）。
11/23 19:30 オーナー「項目を埋めて」（教科書：eBay の検索の絞り込みはこの欄を見る。空欄が多いと検索に出る回数が減る）。
- カテゴリごとに eBay から「入れる項目の一覧」（必ず・おすすめ・選べる値）を読む（Taxonomy API）。
- 値は、タイトル・型番・仕入れ先の商品名と説明（cond_note.source_text）に**書いてあることだけ**から決める。推測しない。
  選べる値が決まっている項目（SELECTION_ONLY）は、その一覧にある値だけを入れる。
- 空いている項目と「Does not apply」の項目だけを埋める。入っている値は変えない。
- data/判定/項目の直し.json：{"本番": false, "件数": 20}。本番 false の間はドライラン（前と後を記録するだけ）。
- 12/05 07:57 オーナー「出品中の商品できるだけこのように埋めて！すべての出品中の商品！」（Pokémon の出品の例：分からない項目も NA で埋まっている）：
  設定の「空欄をNAで埋める」が true のときは、本当の値を入れたあと、まだ空いている項目を「Does not apply」で埋める
  （自由に書ける項目と、選べる値に Does not apply/NA がある項目だけ。うその値は入れない）。済んだ品は「NA_日時」。
- 結果は data/判定/項目の直し_結果.json。保存（PUT）のあと読み直して確かめる（10章 3）。"""
import json, os, re, sys, time, unicodedata, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import only_skus, hand_fixed, ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, read_ledger
import cond_note, title_make

CL = {"Content-Language": "en-US"}
P = os.path.join(ROOT, "data", "判定", "項目の直し.json")
RP = os.path.join(ROOT, "data", "判定", "項目の直し_結果.json")
COLORS = [("ブラック|黒", "Black"), ("ホワイト|白", "White"), ("シルバー|銀", "Silver"), ("ゴールド|金色", "Gold"), ("レッド|赤", "Red"),
          ("ブルー|青", "Blue"), ("ネイビー|紺", "Blue"), ("グリーン|緑", "Green"), ("イエロー|黄", "Yellow"), ("ピンク", "Pink"),
          ("オレンジ", "Orange"), ("ブラウン|茶", "Brown"), ("グレー|灰", "Gray"), ("パープル|紫", "Purple"), ("ベージュ", "Beige")]


def nfkc(s):
    return unicodedata.normalize("NFKC", s or "")


def colors_in(t):
    found = {en for rx, en in COLORS if re.search(rx, t)}
    found |= {en for _, en in COLORS if re.search(r"\b%s\b" % en, t, re.I)}
    return found


def facts(title, model, src_name, src):
    """はっきり書いてある事実だけ：{項目の名前の候補: 値}"""
    t_all = nfkc("%s\n%s\n%s" % (title, src_name, src))
    t_name = nfkc("%s %s" % (title, src_name))
    f = {}
    cs = colors_in(t_name)   # 色は商品名だけから（説明はほかの色の話が混ざる）。1色だけのとき
    if len(cs) == 1:
        c = cs.pop()
        watch = re.search(r"watch|腕時計", t_name, re.I)
        for k in (("Dial Color",) if watch else ("Color", "Body Color", "Exterior Color")):   # 時計の名前の色は文字盤の色のことが多い
            f[k] = c
    if re.search(r"ソーラー|タフソーラー|solar", t_all, re.I):
        f["Movement"] = "Solar"
    elif re.search(r"自動巻|オートマチック|automatic", t_all, re.I):
        f["Movement"] = "Automatic"
    elif re.search(r"手巻", t_all):
        f["Movement"] = "Mechanical (Hand-winding)"
    elif re.search(r"クオーツ|クォーツ|quartz", t_all, re.I):
        f["Movement"] = "Quartz"
    if re.search(r"アナデジ|ana-?digi", t_all, re.I):
        f["Display"] = "Analog & Digital"
    elif re.search(r"デジタル(腕)?時計|digital watch", t_all, re.I):
        f["Display"] = "Digital"
    elif re.search(r"アナログ", t_all):
        f["Display"] = "Analog"
    feats = []
    if re.search(r"電波", t_all):
        feats.append("Radio Controlled")
    if re.search(r"\d+\s*(気圧|BAR|bar|m防水|M防水)|\d+\s*m\s*water", t_all, re.I):   # 数字つきの防水だけ
        feats.append("Water Resistant")
    if re.search(r"Bluetooth|ブルートゥース", t_all, re.I):
        feats.append("Bluetooth")
    if re.search(r"クロノグラフ|chronograph", t_name, re.I):   # 12/05 20:31 オーナー「商品詳細すべてNAでうめない？」
        feats.append("Chronograph")
    if feats:
        f["Features"] = feats
    if re.search(r"Bluetooth|ブルートゥース", t_all, re.I):
        f["Connectivity"] = "Bluetooth"
    elif re.search(r"ワイヤレス|wireless", t_name, re.I):
        f["Connectivity"] = "Wireless"
    # 12/05 20:31：男女は商品名にはっきり書いてあるときだけ（Men's・メンズ／Women's・Ladies・レディース／Unisex・ユニセックス）
    if re.search(r"\bmen'?s\b|メンズ|紳士", t_name, re.I) and not re.search(r"women|ladies|レディース|婦人", t_name, re.I):
        f["Department"] = "Men"
    elif re.search(r"women'?s|ladies|レディース|婦人", t_name, re.I) and not re.search(r"\bmen'?s\b|メンズ", t_name, re.I):
        f["Department"] = "Women"
    elif re.search(r"unisex|ユニセックス|男女兼用", t_name, re.I):
        f["Department"] = "Unisex Adult"
    # ズーム・画素数・液晶の大きさは、説明文のほかの数字を拾ってまちがえることがあるので入れない（ドライランで分かった）
    if re.search(r"フィルムカメラ|film camera|35mm", t_all, re.I):
        f["Film Format"] = "35mm"
    if model and model.lower() not in ("does not apply", "n/a", "na", "unknown") and re.search(r"\d", model) and not re.match(r"(?i)gen\s*\d", model):
        f["MPN"] = model
    # 12/05 21:04 オーナー「はい」：はい／いいえの欄を本当の値で。どの品も改造・手作り・店の保証は無い
    for k in ("Customized", "Modified Item", "Handmade", "Seller Warranty"):
        f[k] = "No"
    # 箱・保証書・説明書は仕入れ先に書いてあるときだけ（「なし・無し・欠品・本体のみ」は No）
    only = re.search(r"本体のみ|本体だけ|body only", t_all, re.I)
    for k, rx in (("With Original Box/Packaging", r"元箱|外箱|化粧箱|箱"), ("With Papers", r"保証書|ギャランティ"), ("With Manual/Booklet", r"取扱説明書|取説|説明書|マニュアル")):
        neg = re.search(r"(%s)[\s:：はがもの]{0,3}(なし|無し|ナシ|ありません|ございません|欠品|無)" % rx, t_all)
        pos = None if neg else (re.search(r"(%s)[\s:：はがもの]{0,3}(あり|有り|付き|付属|つき|付|同梱)" % rx, t_all) or
                                re.search(r"(付属品|付属|内容物|同梱物?|セット内容)[^。\n]{0,40}?(%s)" % rx, t_all))
        if neg or (only and not pos):
            f[k] = "No"
        elif pos:
            f[k] = "Yes"
    if re.search(r"日本製|made in japan|国産", t_all, re.I):
        f["Country of Origin"] = "Japan"
    elif re.search(r"中国製|made in china", t_all, re.I):
        f["Country of Origin"] = "China"
    return f


def pick(val, meta):
    """選べる値が決まっている項目は、その一覧にある値だけ"""
    vals = [v.get("localizedValue") for v in (meta.get("aspectValues") or [])]
    mode = (meta.get("aspectConstraint") or {}).get("aspectMode")
    want = val if isinstance(val, list) else [val]
    out = []
    for w in want:
        if mode == "SELECTION_ONLY" or vals:
            hit = next((v for v in vals if v and v.lower() == str(w).lower()), None) or \
                  next((v for v in vals if v and re.sub(r"[^a-z0-9]", "", v.lower()) == re.sub(r"[^a-z0-9]", "", str(w).lower())), None)
            if hit:
                out.append(hit)
            elif mode != "SELECTION_ONLY":
                out.append(str(w))
        else:
            out.append(str(w))
    multi = (meta.get("aspectConstraint") or {}).get("itemToAspectCardinality") == "MULTI"
    return out if multi else out[:1]


cfg = load_json(P, {"本番": False, "件数": 20})
live = bool(cfg.get("本番"))
eb = Ebay()
res = load_json(RP, {"品": {}})
done = res.setdefault("品", {})
out = {"時刻": jst(), "本番": live, "直した": [], "予定": [], "失敗": [], "見た": 0}
t_end = time.time() + 60 * float(cfg.get("時間の上限_分", 22))
n_max = int(cfg.get("件数", 20))
meta_cache = {}
rows = [r for r in read_ledger() if r.get("状態") == "出品中" and r.get("offerId") and not r["SKU"].startswith("STK-")]
_ONLY, _HAND = only_skus(), hand_fixed()
if _ONLY:
    rows = [r for r in rows if r.get("SKU") in _ONLY]
    live = True

# 12/05 21:59 オーナー「これから出品する商品も出品商品詳細全て記入して！」：
# 判定と出品・一括の出品のすぐあとに、出したばかりの品（出品日が今日か昨日）だけを本番・NAありで埋める（AF_NEW=1）
if os.environ.get("AF_NEW"):
    import datetime as _dt
    _d0 = (_dt.datetime.utcnow() + _dt.timedelta(hours=9)).date()
    _days = {str(_d0), str(_d0 - _dt.timedelta(days=1))}
    rows = [r for r in rows if (r.get("出品日") or "")[:10] in _days]
    live = True
    cfg = dict(cfg, 本番=True, 空欄をNAで埋める=False, NAを外す=None)   # 12/13 09:46 オーナー「出品中のNAやめて、正確に情報いれて！」：新しい品にも NA は入れない
    t_end = time.time() + 60 * float(os.environ.get("AF_MIN", 6))
    n_max = 100
for r in rows:
    if time.time() > t_end:
        out["時間切れ"] = True
        break
    if len(out["直した"]) + len(out["予定"]) >= n_max:
        break
    sku = r["SKU"]
    if sku in set(cfg.get("除く") or []):   # カテゴリのまちがいの品は、カテゴリを直してから
        continue
    d0 = ({} if sku in _ONLY else done.get(sku, {}))
    if sku in _HAND and not _ONLY:
        continue
    NA = bool(cfg.get("空欄をNAで埋める"))
    RM = cfg.get("NAを外す")   # 12/13 09:46 オーナー「出品中のNAやめて、正確に情報いれて！」：NA の欄を外し、本当の値が分かる欄だけ入れる（版ごとに1回）
    if RM:
        if d0.get("NAを外した版") == RM or d0.get("外す失敗", 0) >= 2:
            continue
    elif NA:
        if (d0.get("NA_日時") and d0.get("NA_版", 1) >= int(cfg.get("NA_版", 1))) or d0.get("NA_失敗", 0) >= 2:
            continue
    elif d0.get("直した日時") or d0.get("失敗", 0) >= 2 or (d0.get("足すものなし") and live):
        continue
    out["見た"] += 1
    try:
        it = eb.inventory_item(sku)
        _, o = eb.call("GET", "/sell/inventory/v1/offer/" + r["offerId"])
        cat = o.get("categoryId")
        if cat not in meta_cache:
            _, a = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_item_aspects_for_category?category_id=" + cat)
            meta_cache[cat] = {x["localizedAspectName"]: x for x in (a or {}).get("aspects") or []}
        meta = meta_cache[cat]
        p = it.setdefault("product", {})
        asp = p.setdefault("aspects", {})
        title = p.get("title") or ""
        model = (asp.get("Model") or asp.get("MPN") or [""])[0]
        src = ""
        if r.get("仕入元URL") and not re.search(r"mercari|amazon\.", r["仕入元URL"]):
            src = cond_note.source_text({"url": r["仕入元URL"], "id": sku})
            time.sleep(2)
        fx = facts(title, model, "", src)
        if model:
            s = title_make.series((asp.get("Brand") or [""])[0], model, "")
            if s:
                fx["Series"] = s
        add = {}
        for name, m in meta.items():
            cur = [v for v in (asp.get(name) or []) if v and v != "Does not apply"]
            if cur or name not in fx:
                continue
            v = pick(fx[name], m)
            if v:
                add[name] = v
        na_add = {}
        # 12/05 08:43 オーナー「Brand・Modelここも確認して！」：MPN が空か NA で、Model に本当の値があれば、MPN は Model と同じ型番（本当の値）
        _mdl = [v for v in (asp.get("Model") or []) if v and v.lower() not in ("does not apply", "na", "n/a")]
        if (NA or RM) and "MPN" in meta and _mdl and "MPN" not in add and \
                not [v for v in (asp.get("MPN") or []) if v and v.lower() not in ("does not apply", "na", "n/a")]:
            add["MPN"] = _mdl[:1]
        NAW = ("does not apply", "not applicable", "n/a", "na")
        rm = []
        if RM:
            for name in list(asp):
                v = [x for x in (asp.get(name) or []) if x]
                if not v or not all(x.strip().lower() in NAW for x in v) or name in add:
                    continue
                if ((meta.get(name) or {}).get("aspectConstraint") or {}).get("aspectRequired"):
                    continue   # eBay が必ず要る欄は外せない（本当の値が分からなければ NA のまま・一覧に残す）
                rm.append(name)
            for k in rm:
                asp.pop(k, None)
            if rm:
                add["_外した"] = list(add.get("_外した", [])) + rm
        if NA:
            for name, m in meta.items():
                if name in add:
                    continue
                if [v for v in (asp.get(name) or []) if v] and not (name in ("Unit Quantity", "Unit Type") and asp.get(name) == ["Does not apply"]):
                    continue
                ac = m.get("aspectConstraint") or {}
                mode = ac.get("aspectMode")
                # 1品ずつ売っているので、数の項目は本当の値で入れる（12/05 08:25 オーナー「すべて埋めて！」）
                if name == "Unit Quantity":
                    na_add[name] = ["1"]
                    continue
                if name == "Unit Type":
                    v = pick("Unit", m)
                    if v:
                        na_add[name] = v
                    continue
                # 決まった形の項目（数・日付・FCC ID・保証の年数など）は NA を受け付けないので入れない
                # 12/05 08:40 オーナー「すべて埋めて！上記の写真みたいに！」：重さ・大きさ・年なども NA で埋める
                # （eBay が NA を断る FCC ID・Durability Guarantee と、商品コードの欄だけ入れない。ほかに断られた欄は送り直しで外す）
                if re.search(r"FCC ID|Durability Guarantee|Device Charging Range|^MPN$|UPC|EAN|ISBN", name, re.I):
                    continue
                vals = [v.get("localizedValue") for v in (m.get("aspectValues") or [])]
                if mode == "SELECTION_ONLY":
                    hit = next((v for v in vals if v and v.lower() in NAW), None)
                    if hit:
                        na_add[name] = [hit]
                else:
                    na_add[name] = ["Does not apply"]
            add.update(na_add)
        _bad0 = [k for k in list(asp) if re.search(r"FCC ID|Durability Guarantee|Device Charging Range", k, re.I) and asp.get(k) == ["Does not apply"]]
        _bad0 += [k for k in list(asp) if k.lower() == "shipping method"]   # 12/05 21:04 オーナー「はい」：前の GAS の古い発送の欄は消す
        for k in _bad0:   # eBay が NA を断る欄に NA が入っていたら外す（12/05 の1回目のまちがい）
            asp.pop(k, None)
        if _bad0 and not add:
            add["_外した"] = _bad0
        if not add:
            if RM and live:
                done[sku] = dict(d0, NAを外した版=RM, 見た日時=jst())
                continue
            done[sku] = dict(d0, 足すものなし=True, 見た日時=jst(), **({"NA_日時": jst(), "NA_版": int(cfg.get("NA_版", 1))} if NA and live else {}))
            continue
        if not live:
            out["予定"].append({"SKU": sku, "カテゴリ": cat, "タイトル": title, "足す": {k: v for k, v in add.items() if k not in na_add and not k.startswith("_")},
                              "NAを外す": rm, "残るNA（必ず要る欄）": sorted(k for k, v in asp.items() if v and all(str(x).strip().lower() in NAW for x in v)),
                              "NAで埋める": sorted(na_add),
                              "今の項目の数": len([1 for v in asp.values() if v and v != ["Does not apply"]])})
            continue
        asp.update({k: v for k, v in add.items() if not k.startswith("_")})
        body = {k: v for k, v in it.items() if k in ("product", "condition", "conditionDescription", "conditionDescriptors", "availability", "packageWeightAndSize", "locale")}
        pw = body.get("packageWeightAndSize") or {}
        if pw and not float((pw.get("weight") or {}).get("value") or 0) > 0:
            pw.pop("weight", None)
            if not pw.get("dimensions") or not all(float(pw["dimensions"].get(k) or 0) > 0 for k in ("length", "width", "height")):
                body.pop("packageWeightAndSize", None)
        for _try in range(4):   # NA を受け付けない項目があれば、その項目の NA だけ外して送り直す
            try:
                eb.call("PUT", "/sell/inventory/v1/inventory_item/" + urllib.parse.quote(sku, safe=""), body, headers=CL)
                break
            except EbayError as e:
                msg = err_text(e)
                # 前の回で在庫の品にだけ入って出品に断られた NA（FCC ID・Durability Guarantee など）も外す
                bad = [k for k in list(asp) if k in msg and (k in na_add or asp.get(k) == ["Does not apply"])]
                if not bad or _try == 3:
                    raise
                for k in bad:
                    na_add.pop(k, None); add.pop(k, None); asp.pop(k, None)
        chk = (eb.inventory_item(sku).get("product") or {}).get("aspects") or {}
        if not all(chk.get(k) for k in add if not k.startswith("_")) or any(chk.get(k) for k in add.get("_外した", [])):
            raise EbayError(0, {"raw": "読み直したら項目が入っていない"})
        if RM:
            d0 = dict(d0, NAを外した版=RM, NAを外した=rm)
        done[sku] = dict(d0, 直した日時=d0.get("直した日時") or jst(), 足した=add, **({"NA_日時": jst(), "NA_版": int(cfg.get("NA_版", 1))} if NA else {}))
        out["直した"].append({"SKU": sku, "足した": add})
    except EbayError as e:
        if RM:
            d0 = dict(d0, 外す失敗=d0.get("外す失敗", 0) + 1)
        done[sku] = dict(d0, 失敗=d0.get("失敗", 0) + 1, **({"NA_失敗": d0.get("NA_失敗", 0) + 1} if cfg.get("空欄をNAで埋める") else {}))
        out["失敗"].append({"SKU": sku, "エラー": err_text(e)[:300]})
if live:
    save_json(P, cfg)
save_json(RP, dict(res, 最後=out))
print("本番" if live else "ドライラン", "見た", out["見た"], "直した", len(out["直した"]), "予定", len(out["予定"]), "失敗", len(out["失敗"]))
