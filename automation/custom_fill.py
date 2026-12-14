"""カテゴリに無い欄（自分で足す項目・カスタムの項目）を、本当の値だけで足す（手で動かす）。
12/05 20:38 オーナー「はい」（カテゴリに無い欄を自分で足す・本当の値が分かる欄だけ）。
- 同じ型番の競合（comp_fill.comps と同じ選び方・最大4品）の項目のうち、eBay のカテゴリに無い名前の欄で、
  2品以上・3分の2以上が同じ値のものだけを足す（NA・Unknown・See description は足さない）。
- 品ごとにちがう欄（色・状態・箱・付属品・年など comp_fill.SKIP_ASPECT）と、送料・返品・出品者のメモ・動作などの欄は足さない。
- 今ある欄・値は変えない。1品の欄は合わせて45個まで（eBay の上限）。
- 12/05 20:41 オーナー「意味ないかはやってみて決める！」：競合2品以上が使っている欄で値が分からないものは「Does not apply」で足す（NAも足す true）。
- data/判定/自分で足す欄.json：{"本番": false, "件数": 20, "時間の上限_分": 25}。本番 false はドライラン。
- 結果：data/判定/自分で足す欄_結果.json。保存（PUT）のあと読み直して確かめる。"""
import collections, os, re, sys, time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import only_skus, hand_fixed, ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, read_ledger, settings, timetable
import comp_fill

P = os.path.join(ROOT, "data", "判定", "自分で足す欄.json")
RP = os.path.join(ROOT, "data", "判定", "自分で足す欄_結果.json")
NG_NAME = re.compile(r"ship|return|seller|note|payment|handling|test|work|function|grade|rank|cosmetic|condition|item number|sku|listing|"
                     r"non-domestic|bundle|modified|prop 65|warranty|guarantee|fcc|price|offer|location|dispatch|feedback|"
                     r"japan|import|export|duty|tax|restock|authentic|genuine|rare|limited|edition|collect|gift|^type$|age|gender|manufacturer|character|language|gtin", re.I)
NA_TRY = True
NG_VAL = re.compile(r"does not apply|^n/?a$|unknown|see (description|photo|picture)|^none$|^-$|^yes$|^no$|japan|tested|working|excellent|mint|"
                    r"good|used|new|rare|limited|free|ship", re.I)


def main():
    cfg = load_json(P, {"本番": False, "件数": 20})
    live = bool(cfg.get("本番"))
    eb = Ebay()
    rows = read_ledger()
    _ONLY, _HAND = only_skus(), hand_fixed()
    _HAND |= {r["SKU"] for r in read_ledger() if str(r.get("SKU", "")).startswith("GFG-")}   # 12/14 フィギュア：型番で競合を探す直しはしない
    if _ONLY:
        rows = [r for r in rows if r.get("SKU") in _ONLY]
        live = True

    me = (settings().get("店", {}) or {}).get("セラー名", "ihdj_81").lower()
    my_ids = {r.get("eBayの出品ID") for r in rows}
    floor = int((timetable("判定と出品") or {}).get("Browseの残りの下限", 300)) + 100
    left = int((eb.browse_remaining() or {}).get("remaining") or 0)
    res = load_json(RP, {"品": {}})
    done = res.setdefault("品", {})
    out = {"時刻": jst(), "本番": live, "直した": [], "予定": [], "失敗": [], "見た": 0}
    t_end = time.time() + 60 * float(cfg.get("時間の上限_分", 25))
    n_max = int(cfg.get("件数", 20))
    global NA_TRY
    NA_TRY = bool(cfg.get("NAも足す", True))
    meta_cache = {}
    for r in rows:
        if r.get("状態") != "出品中" or not r.get("offerId") or r["SKU"].startswith("STK-"):
            continue
        if time.time() > t_end:
            out["時間切れ"] = True
            break
        if len(out["直した"]) + len(out["予定"]) >= n_max:
            break
        if left - eb.browse_n < floor:
            out["Browseの下限で止めた"] = True
            break
        sku = r["SKU"]
        d0 = ({} if sku in _ONLY else done.get(sku, {}))
        if sku in _HAND and not _ONLY:
            continue
        if d0.get("直した日時") or d0.get("失敗", 0) >= 2 or (live and d0.get("足すものなし")):
            continue
        out["見た"] += 1
        try:
            it = eb.inventory_item(sku)
            _, o = eb.call("GET", "/sell/inventory/v1/offer/" + r["offerId"])
            cat = str(o.get("categoryId") or "")
            if cat not in meta_cache:
                _, a = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_item_aspects_for_category?category_id=" + cat)
                meta_cache[cat] = {x["localizedAspectName"].lower() for x in (a or {}).get("aspects") or []}
            meta = meta_cache[cat]
            p = it.setdefault("product", {})
            asp = p.setdefault("aspects", {})
            have = {k.lower() for k in asp}
            brand = (asp.get("Brand") or [""])[0]
            model = (asp.get("Model") or asp.get("MPN") or [""])[0]
            if not brand or not model or not re.search(r"\d", model) or model.lower() == "does not apply":
                done[sku] = dict(d0, 足すものなし=True, 理由="ブランドか型番が無い")
                continue
            cs = comp_fill.comps(eb, brand, model, cat, me, my_ids)
            if len(cs) < 2:
                done[sku] = dict(d0, 足すものなし=True, 理由="同じ型番の競合が2品未満")
                continue
            vals = collections.defaultdict(list)
            names = {}
            for c in cs:
                try:
                    eb.browse_n += 1
                    _, g = eb.call("GET", "/buy/browse/v1/item/" + urllib.parse.quote(c["itemId"], safe=""), kind="app", headers=comp_fill.HD)
                except EbayError:
                    continue
                seen = {}
                for x in g.get("localizedAspects") or []:
                    n = str(x.get("name") or "").strip()
                    v = str(x.get("value") or "").strip()
                    if n and v:
                        seen.setdefault(n.lower(), set()).add(v)
                        names.setdefault(n.lower(), n)
                for k, v in seen.items():
                    vals[k].append(v)
                time.sleep(0.3)
            add = {}
            na_add = {}
            room = 45 - len(asp)
            for key, lists in sorted(vals.items(), key=lambda kv: -len(kv[1])):
                if room <= 0:
                    break
                if key in meta or key in have or NG_NAME.search(key) or len(names[key]) > 40:
                    continue
                if comp_fill.SKIP_ASPECT.search(key):   # 品ごとにちがう欄は本当の値を入れず、試しのときだけ NA
                    if NA_TRY and len(lists) >= 2 and not re.search(r"country|region|unit|brand|model|mpn|upc|ean|isbn", key):
                        na_add[names[key]] = ["Does not apply"]
                    continue
                cnt = collections.Counter()
                orig = {}
                for s in lists:
                    for v in s:
                        cnt[v.lower()] += 1
                        orig.setdefault(v.lower(), v)
                (top, n), = cnt.most_common(1)
                if re.search(r"[a-z]{3,}[A-Z][a-z]+[A-Z]|recommended", orig[top]):   # くっついた言葉（Fixed/PrimeManualAuto など）は足さない
                    continue
                if n >= 2 and n * 3 >= len(lists) * 2 and not NG_VAL.search(top) and len(top) <= 65:
                    add[names[key]] = [orig[top]]   # 2品以上・3分の2以上が同じ値＝本当の値
                    room -= 1
                elif NA_TRY and len(lists) >= 2:
                    na_add[names[key]] = ["Does not apply"]   # 12/05 20:41 オーナー「意味ないかはやってみて決める！」：値が分からない欄は NA
            for k, v in list(na_add.items()):
                if room <= 0:
                    break
                add[k] = v
                room -= 1
            if not add:
                done[sku] = dict(d0, 足すものなし=True, 理由="競合に同じ値の自分で足す欄が無い")
                continue
            plan = {"SKU": sku, "出品ID": r.get("eBayの出品ID"), "競合": len(cs), "足す欄": add}
            if not live:
                out["予定"].append(plan)
                continue
            asp.update(add)
            body = {k: v for k, v in it.items() if k in ("product", "condition", "conditionDescription", "conditionDescriptors", "availability", "packageWeightAndSize", "locale")}
            pw = body.get("packageWeightAndSize") or {}
            if pw and not float((pw.get("weight") or {}).get("value") or 0) > 0:
                pw.pop("weight", None)
                if not pw.get("dimensions") or not all(float(pw["dimensions"].get(k) or 0) > 0 for k in ("length", "width", "height")):
                    body.pop("packageWeightAndSize", None)
            for _try in range(4):   # NA を受け付けない欄（Device Charging Range など）があれば、その欄の NA を外して送り直す
                try:
                    eb.call("PUT", "/sell/inventory/v1/inventory_item/" + urllib.parse.quote(sku, safe=""), body, headers=comp_fill.CL)
                    break
                except EbayError as e:
                    msg = err_text(e)
                    bad = [k for k in list(asp) if k in msg and asp.get(k) == ["Does not apply"]]
                    if not bad or _try == 3:
                        raise
                    for k in bad:
                        asp.pop(k, None); add.pop(k, None)
            chk = (eb.inventory_item(sku).get("product") or {}).get("aspects") or {}
            if not all(chk.get(k) for k in add):
                raise EbayError(0, {"raw": "読み直したら入っていない"})
            done[sku] = dict(d0, 直した日時=jst(), 足した=add)
            out["直した"].append(plan)
        except EbayError as e:
            done[sku] = dict(d0, 失敗=d0.get("失敗", 0) + 1)
            out["失敗"].append({"SKU": sku, "エラー": err_text(e)[:300]})
    out["Browseを使った"] = eb.browse_n
    if live:
        cfg["本番"] = bool(out.get("時間切れ"))
        save_json(P, cfg)
    save_json(RP, dict(res, 最後=out))
    print("本番" if live else "ドライラン", "見た", out["見た"], "直した", len(out["直した"]), "予定", len(out["予定"]), "失敗", len(out["失敗"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
