"""仕入れ先の言葉から、タイトルに入れる本当の言葉を読む（12/16 22:51 オーナー「すべていれて！今後の出品もこうのようにして！」）。
ほかのセラー（everyday.gj.shop・kiyoshi_378）のタイトルの形に合わせる：
 A 状態を「Used」だけでなく具体的に（Unopened・Sealed・Opened・Displayed・Loose・w/ Box・Complete）
 B メーカー名・スケール（1/8 Scale）・材質（PVC・Sofubi・Die-cast）・大きさ（25cm）
 C 年（仕入れ先に発売年・製造年が書いてあるときだけ）
21章のとおり、仕入れ先の商品名・説明に書いてある言葉だけ。分からないことは書かない。
"""
import re

MAKER_JP = [(r"BANDAI\s*SPIRITS|バンダイスピリッツ", "Bandai Spirits"), (r"バンプレスト|BANPRESTO", "Banpresto"),
            (r"バンダイ|BANDAI|魂ネイション|TAMASHII", "Bandai"), (r"セガ|SEGA", "SEGA"), (r"フリュー|FuRyu|FURYU", "FuRyu"),
            (r"グッドスマイルカンパニー|グッスマ|Good\s*Smile", "Good Smile Company"), (r"マックスファクトリー|Max\s*Factory", "Max Factory"),
            (r"コトブキヤ|壽屋|寿屋|KOTOBUKIYA", "Kotobukiya"), (r"メガハウス|MegaHouse|MEGAHOUSE", "MegaHouse"),
            (r"タイトー|TAITO", "Taito"), (r"アルター|ALTER\b", "Alter"), (r"メディコス|Medicos|MEDICOS", "Medicos"),
            (r"海洋堂|KAIYODO", "Kaiyodo"), (r"タカラトミー|TAKARA\s*TOMY", "Takara Tomy"), (r"アニプレックス|Aniplex", "Aniplex"),
            (r"フリーイング|FREEing", "FREEing"), (r"ユニオンクリエイティブ|Union\s*Creative", "Union Creative"),
            (r"メディコム|MEDICOM", "Medicom Toy"), (r"コナミ|KONAMI", "Konami"), (r"任天堂|Nintendo", "Nintendo"), (r"サンリオ|Sanrio", "Sanrio"),
            (r"エポック|EPOCH", "Epoch"), (r"ポピー|Popy", "Popy"), (r"ブルマァク|Bullmark", "Bullmark")]
NEG = r"(なし|無し|ありません|無い|ない|欠品|不明|×)"


def _near(text, word, neg=NEG, span=6):
    """word が書いてあって、すぐあとに打ち消しが無いか"""
    for m in re.finditer(word, text):
        if not re.match(r"[\s:：]*" + neg, text[m.end(): m.end() + span]):
            return True
    return False


def spec(jp_title, desc=""):
    """戻り値 dict：cond（状態の言葉のリスト）・maker・scale・material・size・year"""
    t = (jp_title or "").replace("　", " ")
    d = (desc or "").replace("　", " ")
    d = re.sub(r"(関連|検索用|検索ワード|キーワード|#)[\s\S]{0,400}$", "", d)   # 検索用の言葉は数えない
    both = t + "\n" + d
    out = {"cond": [], "maker": "", "scale": "", "material": "", "size": "", "year": ""}
    # A 状態
    opened = re.search(r"開封(済|品|しました|後|して)|一度開封|開封のみ|開封済み|内袋開封|取り出し", both)
    if re.search(r"未開封", both) and not opened:
        out["cond"].append("Sealed" if re.search(r"シュリンク|シュリンク付|未開封未使用|新品未開封", both) and not re.search(r"シュリンク(なし|無し)", both) else "Unopened")
    elif opened:
        out["cond"].append("Opened")
    if re.search(r"展示品|飾って(い|おり)|飾っていた|ディスプレイ(して|品)|部屋に飾", both):
        out["cond"].append("Displayed")
    if re.search(r"箱(なし|無し|無)|本体のみ|外箱(なし|無し)|箱は(ありません|付きません|処分)", both):
        out["cond"].append("Loose")
    elif _near(both, r"(元箱|外箱|箱)(あり|有り|付き|付|有)") or re.search(r"箱(あり|有り|付き)", both):
        out["cond"].append("w/ Box")
    if re.search(r"欠品なし|欠品無し|欠品は(ありません|ない)|付属品(完備|全て|すべて)|完品|フルセット|コンプリート", both) and not re.search(r"欠品(あり|有り)", both):
        out["cond"].append("Complete")
    # B メーカー・スケール・材質・大きさ
    for pat, mk in MAKER_JP:
        if re.search(pat, t) or re.search(r"(メーカー|発売元|販売元)\s*[:：]?\s*(" + pat + ")", d):
            out["maker"] = mk
            break
    m = re.search(r"(?<!\d)1\s*/\s*(\d{1,2})(?!\d)\s*(スケール|scale|フィギュア|完成品|PVC)?", both, re.I)
    if m and 2 <= int(m.group(1)) <= 12 and (m.group(2) or re.search(r"スケール|scale", both, re.I)):
        out["scale"] = "1/%s Scale" % m.group(1)
    if re.search(r"ソフビ|ソフトビニール|soft\s*vinyl|sofubi", both, re.I):
        out["material"] = "Sofubi"
    elif re.search(r"ダイキャスト|die[\s-]?cast|超合金", both, re.I):
        out["material"] = "Die-cast"
    elif re.search(r"\bPVC\b", both, re.I):
        out["material"] = "PVC"
    m = re.search(r"(全高|高さ|全長|サイズ)\s*[:：]?\s*(約|およそ)?\s*(\d{1,2}(?:\.\d)?)\s*(cm|センチ|㎝)", both, re.I)
    if m and 3 <= float(m.group(3)) <= 60:
        out["size"] = "%scm" % re.sub(r"\.0$", "", m.group(3))
    else:
        m = re.search(r"(全高|高さ|全長)\s*[:：]?\s*(約|およそ)?\s*(\d{2,3})\s*(mm|ミリ|㎜)", both, re.I)
        if m and 30 <= int(m.group(3)) <= 600:
            out["size"] = "%smm" % m.group(3)
    # C 年：発売年・製造年と書いてあるときだけ（買った年・出品の年は使わない）
    m = re.search(r"((?:19[5-9]\d|20[0-2]\d))\s*年\s*(?:\d{1,2}\s*月)?\s*(?:\d{1,2}\s*日)?\s*(?:に)?\s*(発売|製|製造|発行|稼働|登場|リリース|頃の|当時)", both) or \
        re.search(r"(?:発売|製造|発行|稼働)(?:日|年|時期)?\s*[:：]?\s*((?:19[5-9]\d|20[0-2]\d))", both) or \
        re.search(r"((?:19[5-9]\d|20[0-2]\d))\s*年\s*(?:\d{1,2}\s*月)?\s*(?:プライズ|景品)", both)
    if m and not re.search(r"(購入|買い|入手|手に入れ)", both[max(0, m.start() - 6): m.end() + 8]):
        out["year"] = m.group(1)
    return out


def _has(t, w):
    return re.search(r"(?<![A-Za-z0-9/])" + re.escape(w) + r"(?![A-Za-z0-9])", t, re.I) is not None


def apply(title, sp, limit=80):
    """今のタイトルに、仕入れ先の言葉を当てる。戻り値（新しいタイトル, 足した言葉）。
    - 状態：「Used」を具体的な言葉に変える（具体的な言葉が無ければ状態の言葉は書かない・12/17）。New は New のまま後ろに Sealed／Unopened を足す。
    - メーカー名はいちばん前に（もう入っていれば動かさない）。
    - スケール → 年 → 材質 → 大きさ の順に、80文字に入るだけ足す。今のタイトルのほかの言葉は消さない。"""
    sp = sp or {}
    t = re.sub(r"\s+", " ", title or "").strip()
    t = re.sub(r"(?<![\w-])Used(?=(?:\s+-\s+\w+)?\s+From Japan$)", "", t).strip()   # 12/17 08:07：Used は書かない
    t = re.sub(r"\s+", " ", t)
    m = re.search(r"\s+((?:Tested Working\s+)?)(?:(New)\s+)?((?:-\s+\w+\s+)?)From Japan$", t)
    if not m:
        return t, []
    base, tw, nu = t[: m.start()], m.group(1), (m.group(2) or "")
    cond = [c for c in sp.get("cond") or [] if not _has(base, c)]
    if nu == "New":
        cond = [c for c in cond if c in ("Sealed", "Unopened", "w/ Box", "Complete")]
        state = " ".join(["New"] + cond[:1])
    else:
        cond = [c for c in cond if c not in ("Sealed", "Unopened")] or ([c for c in cond if c in ("Sealed", "Unopened")] and ["Unopened"])
        state = " ".join(cond[:3])
    added = [] if state in ("New", "") else [state]

    def tail():
        return " " + ((tw + state).strip() + " From Japan").strip()
    while len(base) + len(tail()) > limit and " " in state and state != "New":
        state = state.rsplit(" ", 1)[0]   # 長すぎるときは状態の言葉を後ろから減らす
    if len(base) + len(tail()) > limit:
        return t, []
    mk = sp.get("maker") or ""
    if mk and not any(_has(base, w) for w in mk.split() if len(w) > 3) and len(mk) + 1 + len(base) + len(tail()) <= limit:
        base = mk + " " + base
        added.append(mk)
    for k in ("scale", "year", "material", "size"):
        v = sp.get(k) or ""
        if not v or _has(base, v) or (k == "scale" and re.search(r"(?<!\d)" + re.escape(v.split()[0]) + r"(?!\d)", base)):
            continue
        if len(base) + 1 + len(v) + len(tail()) <= limit:
            base = base + " " + v
            added.append(v)
    return base + tail(), added
