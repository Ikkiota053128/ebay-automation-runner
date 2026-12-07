"""昔の名品の型番を型番リストに足す（手で動かす）。12/04 16:10 オーナー「はい」（案A）。
日本の昔のフィルムカメラ・エフェクター・時計（下の CANDS）を eBay（Browse・即決・中古）で数え、
同じ型番の中古が3件以上・送料込みの中央値 $70〜$1,000 の型番だけを足す。付属品・ジャンク・本・決めごとAは数えない。
VINTAGE_LIVE=1 のときだけ data/型番リスト/追加.json に足す（cond 中古）。どちらでも data/型番リスト/昔の名品.json に一覧を書く。"""
import os, re, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, browse_stopped
from price_adjust import JUNK, BOOK, REF_ACC, ACC
from flea_sweep import gas_get_models
import judge

CANDS = [
    # フィルムカメラ
    ("Nikon", "FM2"), ("Nikon", "FE2"), ("Nikon", "FM3A"), ("Nikon", "FM"), ("Nikon", "FE"), ("Nikon", "F3"), ("Nikon", "F2"), ("Nikon", "FA"),
    ("Nikon", "F4"), ("Nikon", "F801"), ("Nikon", "L35AF"), ("Nikon", "28Ti"), ("Nikon", "35Ti"),
    ("Canon", "AE-1 Program"), ("Canon", "AE-1"), ("Canon", "A-1"), ("Canon", "F-1"), ("Canon", "FTb"), ("Canon", "Canonet QL17"),
    ("Canon", "AF35M"), ("Canon", "Autoboy"), ("Canon", "T90"), ("Canon", "EOS-1V"),
    ("Olympus", "OM-1"), ("Olympus", "OM-2"), ("Olympus", "OM-4"), ("Olympus", "OM-10"), ("Olympus", "XA"), ("Olympus", "Trip 35"),
    ("Olympus", "mju II"), ("Olympus", "Pen F"), ("Olympus", "Pen EE"),
    ("Pentax", "K1000"), ("Pentax", "ME Super"), ("Pentax", "MX"), ("Pentax", "LX"), ("Pentax", "Spotmatic"), ("Pentax", "Espio"),
    ("Minolta", "X-700"), ("Minolta", "X-570"), ("Minolta", "SRT-101"), ("Minolta", "Hi-Matic 7s"), ("Minolta", "TC-1"), ("Minolta", "CLE"),
    ("Yashica", "Electro 35"), ("Yashica", "T4"), ("Yashica", "Mat-124G"), ("Konica", "C35"), ("Konica", "Big Mini"), ("Konica", "Hexar"),
    ("Ricoh", "GR1"), ("Ricoh", "GR1s"), ("Fujifilm", "TIARA"), ("Fujifilm", "GA645"), ("Mamiya", "C330"), ("Mamiya", "645 Pro"),
    ("Bronica", "ETRS"), ("Contax", "T2"), ("Contax", "G1"), ("Contax", "RTS"), ("Contax", "Aria"), ("Contax", "167MT"),
    # エフェクター（日本製の古い型番）
    ("BOSS", "OD-1"), ("BOSS", "CE-2"), ("BOSS", "DM-2"), ("BOSS", "BF-2"), ("BOSS", "PH-1"), ("BOSS", "DD-2"), ("BOSS", "HM-2"),
    ("BOSS", "CS-2"), ("BOSS", "OC-2"), ("BOSS", "SG-1"), ("BOSS", "DF-2"), ("BOSS", "TW-1"), ("BOSS", "CE-3"), ("BOSS", "VB-2"),
    ("BOSS", "PS-2"), ("BOSS", "DC-2"), ("BOSS", "SP-1"), ("BOSS", "OD-2"), ("BOSS", "PN-2"), ("BOSS", "MZ-2"), ("BOSS", "DD-3"),
    ("Ibanez", "TS9"), ("Ibanez", "TS808"), ("Ibanez", "CS9"), ("Ibanez", "AD9"), ("Ibanez", "PT9"), ("Ibanez", "FL9"), ("Ibanez", "SD9"),
    ("Ibanez", "TS5"), ("Ibanez", "AD80"), ("Ibanez", "CP9"), ("Maxon", "OD808"), ("Maxon", "AD9"), ("Maxon", "OD-9"), ("Maxon", "CP9Pro"),
    ("Guyatone", "PS-031"), ("Arion", "SCH-1"), ("Yamaha", "CH-01"), ("Roland", "AP-7"), ("Roland", "RE-201"),
    # 時計（昔の日本の時計）
    ("Seiko", "6139"), ("Seiko", "6138"), ("Seiko", "6105"), ("Seiko", "6309"), ("Seiko", "6119"), ("Seiko", "5606"), ("Seiko", "4006"),
    ("Seiko", "7A28"), ("Seiko", "7A38"), ("Seiko", "H556"), ("Seiko", "7T32"), ("Seiko", "6306"), ("Seiko", "7548"), ("Seiko", "6458"),
    ("King Seiko", "5625"), ("King Seiko", "5626"), ("King Seiko", "4502"), ("Grand Seiko", "5645"), ("Grand Seiko", "9581"),
    ("Citizen", "8110"), ("Citizen", "Seven Star"), ("Citizen", "Leopard"), ("Citizen", "Promaster 8203"), ("Citizen", "Crystron"),
    ("Orient", "King Diver"), ("Casio", "DW-5000C"), ("Casio", "DW-5200C"), ("Casio", "DW-5700C"), ("Casio", "AE-1000W"),
]


def key(s):
    return re.sub(r"[^0-9A-Z]", "", str(s).upper())


def main():
    global CANDS
    live = os.environ.get("VINTAGE_LIVE") == "1"
    # 12/07 22:34 オーナー「この商品深堀して、兄弟も探して明日から出品して！」：SIB_CANDS（[[メーカー, 型番], ...]）で候補を差し替え、
    # 結果は SIB_OUT（data/型番リスト/ の下のファイル名）に書く。もうリストにある型番も相場を調べる（深掘り）
    sib = os.environ.get("SIB_CANDS")
    if sib:
        import json as _j
        CANDS = [tuple(x) for x in _j.loads(sib)]
    eb = Ebay()
    if not eb.ready() or browse_stopped():
        print("eBay の鍵が無いか、検索を止めている")
        return 0
    have = set()
    try:
        have = {key(m.get("model")) for m in gas_get_models()}
    except Exception:
        pass
    add_p = os.path.join(ROOT, "data", "型番リスト", "追加.json")
    add = load_json(add_p, [])
    have |= {key(a.get("model")) for a in add}
    res, out = [], []
    for mk, md in CANDS:
        if key(md) in have and not sib:
            res.append({"メーカー": mk, "型番": md, "結果": "もうリストにある"})
            continue
        try:
            items = eb.browse("%s %s" % (mk, md), "buyingOptions:{FIXED_PRICE},conditions:{USED}", limit=100)
        except EbayError as e:
            res.append({"メーカー": mk, "型番": md, "結果": "検索できなかった " + err_text(e)[:80]})
            continue
        ps, ex = [], ""
        for it in items:
            t = it.get("title", "")
            if key(md) not in key(t) or JUNK.search(t) or BOOK.search(t) or REF_ACC.search(t) or ACC.search(t) or judge.RULE_OUT.search(t):
                continue
            p = float((it.get("price") or {}).get("value") or 0) + float(((it.get("shippingOptions") or [{}])[0].get("shippingCost") or {}).get("value") or 0)
            if p > 0:
                ps.append(p)
                ex = ex or t
        med = round(statistics.median(ps), 2) if ps else 0
        ok = len(ps) >= 3 and 70 <= med <= 1000
        inlist = key(md) in have
        res.append({"メーカー": mk, "型番": md, "中古の件数": len(ps), "中央値": med, "最安": round(min(ps), 2) if ps else 0,
                    "例": ex[:80], "結果": ("もうリストにある" if inlist else "足す") if ok else "足さない"})
        if ok and not inlist:
            out.append({"maker": mk, "model": md, "n": len(ps), "med": med, "例": ex[:80], "cond": "中古", "足した日時": jst(),
                        "なぜ": (os.environ.get("SIB_WHY") or "昔の名品（12/04 16:10 オーナー「はい」）") + "・eBay 中古 %d件・中央値 $%.0f" % (len(ps), med)})
    if live and out:
        save_json(add_p, add + out)
    save_json(os.path.join(ROOT, "data", "型番リスト", os.environ.get("SIB_OUT") or "昔の名品.json"), {"時刻": jst(), "本番": live, "足す": [a["model"] for a in out], "全部": res})
    print("本番" if live else "ドライラン", "候補", len(CANDS), "／足す", len(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
