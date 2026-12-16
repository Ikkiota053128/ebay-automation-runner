"""出品の編集（12/13 16:20 オーナー「この仕組みお金かけずにつくって！出品中の商品AI編集もいれて！」）。
管理画面の「📝 出品を編集」「✨ AI編集」→ GitHub の Issue（データ置き場）→ 受け口が data/手動/編集待ち.json に入れる → このプログラム（10分おき）が eBay に反映する。
- 項目の直し：タイトルと Item specifics を「全部入れかえ」（Inventory API の在庫の品を PUT・消した項目は消える）。値は前後の空白・行末の「\\」「¥」を消し、
  1項目の値は30個まで・名前と値は65文字まで。eBay がエラーで名前を出した項目だけ外して送り直す（10回まで）。送ったあと読み直して確かめる。
  直した品は data/判定/手で直した.json に入れ、自動の項目・タイトル・説明の直しで上書きしない。
- AI編集：その品だけ、プログラムの直しを今すぐやり直す（本当の値の項目 → 競合の値 → 自分で足す欄 → タイトルを80文字に → 説明文を今の形に）。手で直した印は外す。
- 買い手の情報は扱わない。鍵は出さない。"""
import json, os, re, subprocess, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, notify, write_run, mark_started, read_ledger, save_ledger, settings, floor_price, best_offer_terms, num

NAME = "出品の編集"
Q = os.path.join(ROOT, "data", "手動", "編集待ち.json")
HAND = os.path.join(ROOT, "data", "判定", "手で直した.json")
CL = {"Content-Language": "en-US"}


def clean(asp):
    out = {}
    for k, vs in (asp or {}).items():
        k = re.sub(r"\s+", " ", str(k)).strip()[:65]
        if not k or re.fullmatch(r"(?i)condition|item condition|状態", k):
            continue
        if isinstance(vs, str):
            vs = vs.split("|")
        vv = []
        for v in vs:
            v = re.sub(r"[\\¥\s]+$", "", str(v)).strip()[:65]
            if v and v.lower() not in ("n/a", "unknown", "不明", "-") and v not in vv:
                vv.append(v)
        if vv:
            out[k] = vv[:30]
    return out


def save_specs(eb, sku, title, asp):
    it = eb.inventory_item(sku)
    body = {k: v for k, v in it.items() if k in ("product", "condition", "conditionDescription", "conditionDescriptors", "availability", "packageWeightAndSize", "locale")}
    p = body.setdefault("product", {})
    if title:
        p["title"] = title[:80]
    p["aspects"] = dict(asp)
    pw = body.get("packageWeightAndSize") or {}
    if pw and not float((pw.get("weight") or {}).get("value") or 0) > 0:
        body.pop("packageWeightAndSize", None)
    dropped = []
    for _ in range(10):
        try:
            eb.call("PUT", "/sell/inventory/v1/inventory_item/" + urllib.parse.quote(sku, safe=""), body, headers=CL)
            break
        except EbayError as e:
            msg = err_text(e)
            bad = [k for k in list(p["aspects"]) if k in msg]
            if not bad:
                raise
            for k in bad:
                p["aspects"].pop(k, None)
                dropped.append(k)
    chk = (eb.inventory_item(sku).get("product") or {})
    return chk, dropped


def fix_ship(eb, sku, ship, duty=None):
    """台帳の海外送料を直し、利益の下限の値段（フロア）を出し直して値段を直す。
    前の値段が前のフロアの近く（$0.50以内）なら新しいフロアへ（下げも上げも）。そうでなければ今の値段のまま（新しいフロアより安ければフロアへ上げる）。
    オファーの値段と値下げ交渉を直し → GetItem で出品の値段を確かめ → 台帳を合わせる。"""
    import re
    if ship is not None and not (100 <= ship <= 100000):
        raise RuntimeError("送料の数がおかしい（%s）" % ship)
    cfg = settings()
    rows = read_ledger()
    r = next((x for x in rows if x["SKU"] == sku), None)
    if not r or r.get("状態") != "出品中" or not r.get("offerId"):
        raise RuntimeError("出品中でない・offerId が無い")
    old_ship = num(r.get("出品時の海外送料(円)")) or 0
    old_fp = floor_price(r, cfg)
    old_p = num(r.get("売値(ドル)")) or 0
    old_duty = r.get("関税率")
    if ship is None:
        ship = int(old_ship)
    r["出品時の海外送料(円)"] = str(ship)
    if duty is not None:   # 12/15 10:21 オーナー「漫画とゲームソフトは関税かからない！ゼロ」
        r["関税率"] = str(duty)
    fp = floor_price(r, cfg)
    if fp is None:
        raise RuntimeError("フロアが出せない（台帳の値が足りない）")
    fp = round(fp + 0.004, 2)
    price = fp if (old_fp and abs(old_p - old_fp) <= 0.5) or old_p < fp else old_p
    price = round(price, 2)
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
    r["売値(ドル)"] = "%.2f" % price
    r["最後に値段を変えた日時"] = jst()
    what = "関税率 %s→%s" % (old_duty, duty) if duty is not None else "送料 %s円→%s円" % (format(int(old_ship), ","), format(ship, ","))
    r["メモ"] = ((r.get("メモ") or "") + " %sを手で直した %s" % (what, jst()[5:16])).strip()
    save_ledger(rows, ["出品時の海外送料(円)", "関税率", "売値(ドル)", "最後に値段を変えた日時", "メモ"], "送料・関税の直し")
    return "✓ %s：%s・値段 $%.2f → $%.2f（フロア $%.2f）" % (sku, what, old_p, price, fp)


def sync_titles():
    """12/16 台帳のタイトルの欄も eBay に合わせる（前はタイトルを直しても台帳が古いままで、管理画面に前のタイトルが出ていた）。"""
    td = load_json(os.path.join(ROOT, "data", "判定", "タイトルを直した.json"), {})
    rows = read_ledger(); fixed = 0
    for r in rows:
        t = (td.get(r["SKU"]) or {}).get("後")
        if t and r.get("状態") == "出品中" and r.get("タイトル") != t:
            r["タイトル"] = t; fixed += 1
    if fixed:
        save_ledger(rows, ["タイトル"], "タイトルの欄を eBay に合わせる")
        return "台帳のタイトルの欄を%d品 eBay に合わせた" % fixed
    return ""


def main():
    mark_started(NAME)
    q = load_json(Q, [])
    if not q:
        print("編集待ちなし", sync_titles())
        write_run(NAME, True, 0, 0)
        return 0
    eb = Ebay()
    hand = load_json(HAND, {})
    known = {r["SKU"] for r in read_ledger()}
    done, msgs, errs = [], [], 0
    ai = []
    for job in q:
        sku = job.get("SKU")
        if job.get("種類") == "AI編集":
            skus = [s for s in (sku if isinstance(sku, list) else [sku]) if s in known]
            ai += skus
            done.append(job)
            continue
        if sku not in known:
            msgs.append("✗ %s：台帳に無い SKU" % sku)
            done.append(job)
            continue
        if job.get("種類") == "関税の直し":   # 12/15 10:21 オーナー「漫画とゲームソフトは関税かからない！ゼロ」
            try:
                msgs.append(fix_ship(eb, sku, None, float(job.get("関税率") or 0)))
            except (EbayError, RuntimeError, ValueError) as e:
                errs += 1
                msgs.append("✗ %s：関税の直し %s" % (sku, (err_text(e) if isinstance(e, EbayError) else str(e))[:300]))
            done.append(job)
            continue
        if job.get("種類") == "送料の直し":   # 12/15 10:12 オーナー「私が編集して直すから、編集後再度金額変えて、反映させて」
            try:
                msgs.append(fix_ship(eb, sku, int(job.get("送料") or 0)))
            except (EbayError, RuntimeError, ValueError) as e:
                errs += 1
                msgs.append("✗ %s：送料の直し %s" % (sku, (err_text(e) if isinstance(e, EbayError) else str(e))[:300]))
            done.append(job)
            continue
        if job.get("種類") == "タイトルの直し":   # 12/13 18:24 オーナー「ok」：タイトルの改善案を入れる（項目は今のまま）
            try:
                cur = eb.inventory_item(sku).get("product") or {}
                chk, _ = save_specs(eb, sku, (job.get("タイトル") or "").strip(), cur.get("aspects") or {})
                tp = os.path.join(ROOT, "data", "判定", "タイトルを直した.json")
                td = load_json(tp, {}); td[sku] = {"時刻": jst(), "前": cur.get("title"), "後": chk.get("title")}; save_json(tp, td)
                ok = (chk.get("title") or "") == (job.get("タイトル") or "").strip()[:80]
                msgs.append("%s %s：タイトル%d文字%s" % ("✓" if ok else "✗", sku, len(chk.get("title") or ""), "" if ok else "（読み直しで違った）"))
                errs += 0 if ok else 1
            except EbayError as e:
                errs += 1
                msgs.append("✗ %s：%s" % (sku, err_text(e)[:300]))
            done.append(job)
            continue
        try:
            chk, dropped = save_specs(eb, sku, (job.get("タイトル") or "").strip(), clean(job.get("項目")))
            hand[sku] = jst()
            n = len([1 for v in (chk.get("aspects") or {}).values() if v])
            msgs.append("✓ %s：タイトル%d文字・項目%d個%s" % (sku, len(chk.get("title") or ""), n, ("・受け取られなかった項目：" + "・".join(dropped)) if dropped else ""))
        except EbayError as e:
            errs += 1
            msgs.append("✗ %s：%s" % (sku, err_text(e)[:300]))
        done.append(job)
    if ai:
        for s in ai:
            hand.pop(s, None)
        save_json(HAND, hand)
        env = dict(os.environ, ONLY_SKUS=",".join(ai))
        here = os.path.dirname(os.path.abspath(__file__))
        for script in ("aspect_fill.py", "comp_fill.py", "custom_fill.py", "title_fill.py", "desc_fix.py"):
            r = subprocess.run([sys.executable, os.path.join(here, script)], env=env, capture_output=True, text=True, timeout=900)
            last = (r.stdout.strip().splitlines() or [""])[-1][:150]
            print(script, r.returncode, last)
            msgs.append("✨ AI編集 %s：%s" % (script.replace(".py", ""), last or ("エラー %d" % r.returncode)))
        after = {}
        for s in ai:
            try:
                p = eb.inventory_item(s).get("product") or {}
                after[s] = "タイトル%d文字・項目%d個" % (len(p.get("title") or ""), len([1 for v in (p.get("aspects") or {}).values() if v]))
            except EbayError as e:
                after[s] = err_text(e)[:120]
        msgs += ["✨ %s：%s" % kv for kv in after.items()]
    save_json(HAND, hand)
    m = sync_titles()
    if m:
        msgs.append(m)
    save_json(Q, [j for j in q if j not in done])
    log = load_json(os.path.join(ROOT, "data", "手動", "編集の記録.json"), [])
    save_json(os.path.join(ROOT, "data", "手動", "編集の記録.json"), (log + [{"時刻": jst(), "結果": msgs}])[-200:])
    notify("【出品の編集】%s\n%s" % (jst(), "\n".join(msgs[:30])))
    write_run(NAME, errs == 0, len(done), errs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
