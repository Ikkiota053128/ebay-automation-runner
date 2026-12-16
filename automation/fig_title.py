"""フィギュアのタイトルを80文字に近づける（12/16 17:46 オーナー「はい」・21章のとおり本当の言葉だけ）
順番：今のタイトル（Multicolor だけ外す・ほかは消さない）＋足す言葉＋状態＋From Japan
足す言葉は次の順（80文字に収まるだけ）：
 1) Figure（無ければ）
 2) メーカー（Gemini の maker、または同じ品の競合2品以上が使うメーカー名）
 3) 同じ品の競合2品以上が使う言葉（作品名の別の呼び方・キャラクターの名字など。決まった言葉は外す）
"""
import re

MAKERS = ["Bandai Spirits", "Banpresto", "Bandai", "SEGA", "FuRyu", "Good Smile Company", "Good Smile", "Max Factory", "Kotobukiya",
          "MegaHouse", "Taito", "Aniplex", "Alter", "Medicos", "Tamashii Nations", "Kaiyodo", "Union Creative", "Freeing", "Kadokawa"]
LINE_MAKER = [(r"ichiban kuji", "Bandai Spirits"), (r"noodle stopper", "FuRyu"), (r"nendoroid", "Good Smile"), (r"\bfigma\b", "Max Factory"),
              (r"figuarts|s\.h\.figuarts|tamashii", "Bandai"), (r"\bspm\b|super premium|luminasta|premium figure", "SEGA"),
              (r"portrait\.?of\.?pirates|\bp\.o\.p\b|g\.e\.m\.", "MegaHouse"), (r"pop up parade", "Good Smile"), (r"\bdxf\b|grandista|banpresto", "Banpresto")]
STOP = set("""used new pre owned preowned pre-owned japan japanese jp authentic genuine official rare gift xmas christmas free shipping fast ship
ships us usa seller from the a an of for with in on to by item items brand nib nwt mint near box boxed opened unopened sealed tested
lot set bundle complete limited exclusive edition color colour multicolor figure figures figurine prize statue toy toys anime collectible
collection model kit vintage good excellent condition sale ver version series w""".split())


BAN = set("smsp sms hand scale nine mini last one priz masterlise ichiban kuji noodle stopper premium super spm luminasta prize card keychain acrylic badge plush gashapon capsule chibi sd kit plastic diorama base stand dx".split())


def _has(t, w):
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(w) + r"(?![A-Za-z0-9])", t, re.I) is not None


def fill(title, g, comps, limit=80):
    """title：今のタイトル。g：Gemini の答え。comps：同じ品の競合 [(値段, タイトル)…]。戻り値（新しいタイトル, 足した言葉）"""
    t = re.sub(r"\s+", " ", re.sub(r"(?i)\bmulticolou?r\b", " ", title)).strip()
    m = re.search(r"\s+((?:Tested Working\s+)?(?:(?:New|Used|Unopened|Sealed|Opened|Displayed|Loose|w/ Box|Complete)\s+)*(?:-\s+\w+\s+)?From Japan)$", t)
    tail = " " + m.group(1) if m else " From Japan"
    base = t[: m.start()] if m else re.sub(r"(?i)\s*from japan$", "", t)
    room = limit - len(tail)
    added = []

    def add(w):
        nonlocal base
        if not w or _has(base, w) or len(base) + 1 + len(w) > room:
            return False
        base = base + " " + w
        added.append(w)
        return True

    if g.get("_figure", True):
        add("Figure") if not re.search(r"(?i)\bfigur", base) else None
    ctit = [c[1] for c in (comps or [])]
    maker = ""
    gm = str(g.get("maker") or "").strip()
    for mk in MAKERS:
        if gm and mk.lower() in gm.lower():
            maker = mk; break
    if not maker:
        for mk in MAKERS:
            if sum(1 for c in ctit if _has(c, mk)) >= 2:
                maker = mk; break
    if not maker:
        low = (base + " " + str(g.get("line") or "")).lower()
        for pat, mk in LINE_MAKER:
            if re.search(pat, low):
                maker = mk; break
    if maker and not any(_has(base, x) for x in maker.split()):
        add(maker)
    # 3) Gemini の作品名・キャラクター名で、同じ品の競合2品以上のタイトルにそのまま出てくるもの（25章⑩：AIの答えを競合で確かめる）
    for k in ("series", "character"):
        v = re.sub(r"\s+", " ", str(g.get(k) or "")).strip()
        if len(v) >= 4 and sum(1 for c in ctit if v.lower() in c.lower()) >= 2 and v.lower() not in base.lower():
            add(v)
    # 4) 同じ品の競合2品以上が使う2〜4語のつながり（作品名の別の呼び方など）。1語だけの言葉・商品の種類が変わる言葉は足さない（25章⑤）
    grams = {}
    for c in ctit:
        ws = re.findall(r"[A-Za-z][A-Za-z'\-]*", c)
        if len(c) >= 70 and ws:
            ws = ws[:-1]   # 80文字で切れた最後の言葉は使わない
        seen = set()
        for n in (4, 3, 2):
            for i in range(len(ws) - n + 1):
                ph = ws[i:i + n]
                if any(w.lower() in STOP or w.lower() in BAN or len(w) < 2 for w in ph) or not all(w[0].isupper() for w in ph):
                    continue
                key = " ".join(w.lower() for w in ph)
                if key in seen:
                    continue
                seen.add(key)
                grams.setdefault(key, [0, " ".join(ph)])[0] += 1
    skipped = []
    for key, (n, ph) in sorted(grams.items(), key=lambda kv: (-kv[1][0], -len(kv[0]))):
        if n >= max(2, (len(ctit) + 1) // 2) and not all(_has(base, w) for w in ph.split()):   # 競合の半分以上が使う言葉だけ
            if any(key in sk for sk in skipped):
                continue   # 長いほうが入らなかった言葉の一部（Black Rock Shooter → Rock Shooter）は足さない
            if not add(ph):
                skipped.append(key)
    return base + tail, added
