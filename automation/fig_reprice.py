"""フィギュアの毎日の値段の見直し（12/17 19:32 オーナー「はい」・25章⑤⑥）。
出品中のフィギュア（GFG-）を、出したときと同じ見分け（figure_judge.must_ok：シリーズ・キャラクター・賞・番号・くじのシリーズ名・
似た別物の言葉）で今の eBay の競合を読み直し、教科書どおり（第5章）に値段を直す：
- 最安（送料込み）−$1。届かなければ、2番目の＋10%以内なら利益の下限の値段（フロア）。
- それでも届かない品は値段を変えずに知らせる（売れない品は14章の30日・60日の決まりで）。
- 1回で30%より大きい値下げはしない（11/24 の決めごと）。競合が2品未満の品は変えない。
- 米国の送料を別にもらう品（送料を分ける.json）は、競合の合計から送料の分を引いた値段にする（合計で比べる）。
はじめはドライラン（時刻表 フィギュアの値段の見直し → 本番 false）。記録：data/判定/フィギュアの値段の見直し.json"""
import os, re, sys

os.environ.setdefault("KIND", "figure")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, notify, settings, timetable, read_ledger, save_ledger,
                    floor_price, best_offer_terms, ship_charge, num, write_run)
import figure_judge as f
import judge

OUT = os.path.join(ROOT, "data", "判定", "フィギュアの値段の見直し.json")
MAP = os.path.join(ROOT, "data", "フィギュア", "出品の英語.json")


def comps_now(eb, g, cond_used, me, my_ids):
    filt = "buyingOptions:{FIXED_PRICE},conditionIds:{%s}" % ("3000|4000|5000|6000" if cond_used else "1000|1500")
    items = f.browse_both(eb, f.loose_q(g), filt)   # 12/19 16:20 関連の高い順＋安い順
    comps = []
    for it in items:
        t = it.get("title", "")
        if (it.get("seller") or {}).get("username", "").lower() == me or str(it.get("legacyItemId", "")) in my_ids:
            continue
        if f.BAD_EN.search(t) or f.JUNK.search(t) or not f.must_ok(t, g):
            continue
        p = float((it.get("price") or {}).get("value") or 0)
        so = it.get("shippingOptions") or []
        sh = float(so[0]["shippingCost"].get("value") or 0) if so and so[0].get("shippingCost") else 0.0
        if p:
            comps.append((round(p + sh, 2), t[:70], it.get("itemWebUrl", "")))
    comps.sort()
    if comps and g.get("series"):
        sw = [w for w in re.findall(r"[a-z0-9]{4,}", str(g["series"]).lower()) if w not in ("series", "ichiban", "kuji", "figure", "prize", "anime")]
        if sw and not any(any(w in t.lower() for w in sw) for _, t, _u in comps):
            return []
    return comps


def set_price(eb, r, cfg, price, fp):
    _, o = eb.call("GET", "/sell/inventory/v1/offer/" + r["offerId"])
    o["pricingSummary"]["price"] = {"value": "%.2f" % price, "currency": "USD"}
    pol = o.get("listingPolicies") or {}
    pol["bestOfferTerms"] = best_offer_terms(r, cfg, price, fp=fp)
    o["listingPolicies"] = pol
    for k in ("offerId", "status", "listing"):
        o.pop(k, None)
    eb.call("PUT", "/sell/inventory/v1/offer/" + r["offerId"], o, headers={"Content-Language": "en-US"})
    x = eb.trading("GetItem", "<ItemID>%s</ItemID>" % r.get("eBayの出品ID"))
    live = num((re.findall(r"<CurrentPrice[^>]*>([^<]*)</CurrentPrice>", x) or [""])[0])
    if live is None or abs(live - price) > 0.005:
        raise RuntimeError("出品の値段が $%s のまま（$%.2f にならなかった）" % (live, price))


def main():
    cfg = settings()
    tt = timetable("フィギュアの値段の見直し")
    live_mode = bool(tt.get("本番"))
    cap = int(tt.get("1回に値段を変える上限_件", 60))
    maxdrop = float(tt.get("1回の値下げの上限_割合", 0.3))
    me = cfg.get("店", {}).get("セラー名", "").lower()
    rows = read_ledger()
    my_ids = {r.get("eBayの出品ID") for r in rows}
    mm = load_json(MAP, {}) or {}
    targets = [r for r in rows if r.get("状態") == "出品中" and str(r.get("SKU", "")).startswith("GFG-") and r.get("offerId")]
    # くじのシリーズ名（kuji_title）をまだ聞いていない一番くじは、日本語の商品名で Gemini に聞き直す
    need = [r["SKU"] for r in targets if r["SKU"] in mm and "kuji_title" not in (mm[r["SKU"]].get("英語") or {})
            and re.search(r"一番くじ|ichiban", mm[r["SKU"]]["商品名"] + " " + str((mm[r["SKU"]].get("英語") or {}).get("line", "")), re.I)]
    for i in range(0, len(need), 20):
        grp = [{"id": k, "title": mm[k]["商品名"]} for k in need[i:i + 20]]
        try:
            ans, _ = f.ask(grp)
        except Exception as e:
            print("Gemini に聞けなかった：", str(e)[:200]); break
        for k in need[i:i + 20]:
            if ans.get(k):
                mm[k]["英語"]["kuji_title"] = ans[k].get("kuji_title") or ""
    save_json(MAP, mm)
    eb = Ebay()
    res, changed, err = [], 0, 0
    for r in targets:
        sku = r["SKU"]
        x = {"SKU": sku, "タイトル": r.get("タイトル", "")[:70], "今の値段": num(r.get("売値(ドル)")), "URL": "https://www.ebay.com/itm/%s" % r.get("eBayの出品ID")}
        m = mm.get(sku)
        if not m or not (m.get("英語") or {}).get("query"):
            x["結果"] = "見分けが無い（変えない）"; res.append(x); continue
        try:
            if eb.browse_remaining() < int(tt.get("Browseの残りの下限", 300)):
                x["結果"] = "Browse の残りが少ない（次の回に）"; res.append(x); break
        except Exception:
            pass
        try:
            comps = comps_now(eb, m["英語"], (m.get("状態") or "中古") != "新品", me, my_ids)
        except EbayError as e:
            x["結果"] = "エラー：" + err_text(e)[:150]; res.append(x); err += 1
            if e.status == 429:
                break
            continue
        sc = ship_charge(r)
        fp = floor_price(r, cfg)
        x.update(競合=[c[:2] for c in comps[:5]], 競合の数=len(comps), フロア=fp, 送料を別に=sc)
        if fp is None:
            x["結果"] = "フロアが出せない（変えない）"; res.append(x); continue
        fp = round(fp + 0.004, 2)
        if len(comps) < 2:
            x["結果"] = "同じ品の競合が%d品（変えない）" % len(comps); res.append(x); continue
        act = judge.textbook_outlier([c[0] for c in comps])
        L, L2 = act[0], (act[1] if len(act) >= 2 else 0)
        cur = x["今の値段"] or 0
        tgt = round(L - 1 - sc, 2)
        if tgt >= fp:
            new, how = tgt, "最安 $%.2f（送料込み）−$1" % L
        elif L2 and fp + sc <= L2 * 1.1:
            new, how = fp, "利益の下限（2番目 $%.2f ＋10%%以内）" % L2
        else:
            x.update(結果="最安−$1 も2番目の＋10%%にも届かない（変えない・最安 $%.2f／フロアの合計 $%.2f）" % (L, fp + sc)); res.append(x); continue
        if (m.get("状態") or "中古") != "新品":   # 12/17 19:48：中古は同じ品の新品の最安（送料込み）−$1 より高くしない
            nm = f.new_min(eb, m["英語"], me, my_ids)
            x["新品の最安"] = nm
            if nm:
                capi = round(nm - 1 - sc, 2)
                if new > capi:
                    if fp <= capi:
                        new, how = capi, how + "→新品の最安 $%.2f −$1 まで" % nm
                    else:
                        x.update(結果="新品の最安 $%.2f より安くできない（変えない・利益の下限の合計 $%.2f）" % (nm, fp + sc)); res.append(x); continue
        x.update(新しい値段=new, 決め方=how)
        if abs(new - cur) < 0.01:
            x["結果"] = "そのまま"; res.append(x); continue
        if cur and new > cur * (1 + maxdrop):   # 大きく上げる品は、競合の見分けちがいを疑ってオーナーに見せる
            x["結果"] = "%.0f%%の値上げになる（30%%より大きい値上げはしない・オーナーに知らせる）" % ((new / cur - 1) * 100); res.append(x); continue
        if cur and new < cur * (1 - maxdrop):
            x["結果"] = "%.0f%%の値下げになる（30%%より大きい値下げはしない・オーナーに知らせる）" % ((1 - new / cur) * 100); res.append(x); continue
        if changed >= cap:
            x["結果"] = "1回の上限（次の回に）"; res.append(x); continue
        if not live_mode:
            x["結果"] = "変える（ドライラン）"; changed += 1; res.append(x); continue
        try:
            set_price(eb, r, cfg, new, fp)
            r["売値(ドル)"] = "%.2f" % new
            r["最後に値段を変えた日時"] = jst()
            x["結果"] = "変えた"; changed += 1
        except (EbayError, RuntimeError) as e:
            x["結果"] = "失敗：" + (err_text(e) if isinstance(e, EbayError) else str(e))[:200]; err += 1
        res.append(x)
    if live_mode and changed:
        save_ledger(rows, ["売値(ドル)", "最後に値段を変えた日時"], "フィギュアの値段の見直し")
    save_json(OUT, {"時刻": jst(), "本番": live_mode, "品": res})
    import collections
    cnt = collections.Counter(re.sub(r"[（：].*", "", x["結果"]) for x in res)
    msg = "🔁 フィギュアの値段の見直し（%s）%d品：%s" % ("本番" if live_mode else "ドライラン", len(res), "・".join("%s %d" % kv for kv in cnt.most_common()))
    for x in [y for y in res if y.get("新しい値段") and y["結果"] in ("変えた", "変える（ドライラン）")][:15]:
        msg += "\n%s $%.2f → $%.2f（%s）%s" % (x["SKU"], x["今の値段"] or 0, x["新しい値段"], x["決め方"], x["URL"])
    notify(msg[:1900])
    write_run("フィギュアの値段の見直し", ok=err == 0, count=changed, errors=err)
    print(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
