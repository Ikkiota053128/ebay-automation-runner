"""タイトルを教科書の形で作る（11/23 19:25 オーナー「原則は3つだけ覚えてください」・19:26「OK」）。
形：ブランド名 ＋ 型番 ＋ 商品の種類 ＋ 状態・特徴 ＋ 付属品 ＋ From Japan（80文字まで）。
- 状態は仕入れ先が書いた言葉だけから（cond_note の結果）。書いていなければ Used（盛らない）。
- 付属品は仕入れ先の説明で分かったときだけ（w/ Box・w/ Charger など）。
- 型番は仕入れ先の商品名・説明と照合する（check_model）。合わなければ出さない。"""
import re


def norm(s):
    return re.sub(r"[^0-9A-Z]", "", str(s or "").upper().replace("－", "-"))


def check_model(model, *texts):
    """型番（英数字だけにしたもの）が、仕入れ先の商品名・説明のどれかに入っているか"""
    m = norm(model)
    if len(m) < 2:
        return False
    import unicodedata
    return any(m in norm(unicodedata.normalize("NFKC", t or "")) for t in texts)


def cond_word(cond, cn, src=""):
    if cond < 3000:
        return "New"
    n = " ".join(cn.get("notes") or [])
    if re.search(r"ジャンク|部品取り", src or ""):
        return "For Parts"
    m = re.search(r"rank: ([SABCD])", n)
    if "Near mint" in n or (m and m.group(1) == "S"):
        return "Near Mint"
    if "Excellent" in n or (m and m.group(1) == "A"):
        return "Excellent"
    if "Good condition" in n or (m and m.group(1) == "B"):
        return "Good"
    if "Visible signs of use" in n or (m and m.group(1) in "CD"):
        return "Fair"
    return ""   # 12/17 08:07 オーナー「それにして！」：具体的な状態が無ければ Used を書かない（状態は eBay が別に出す）


# 型番の頭からはっきり分かるシリーズ名（買い手が検索する名前）
SERIES = [(r"^Casio$", r"^EX-", "Exilim"), (r"^Casio$", r"^(GA|GW|GST|GMW|DW|GD|GBD|GM|GBA|GR|GG|MTG|MRG|GPR|GWG|GWF|GN|GLX)-", "G-Shock"),
          (r"^Casio$", r"^(BA|BGA|BG|MSG|BGD)-", "Baby-G"), (r"^Panasonic$", r"^DMC-|^DC-", "Lumix"),
          (r"^Sony$", r"^DSC-", "Cyber-shot"), (r"^Sony$", r"^WM-", "Walkman"), (r"^Sony$", r"^MZ-", "MiniDisc Walkman"),
          (r"^Sony$", r"^(HDR|FDR|DCR)-", "Handycam"), (r"^Canon$", r"^IXY", "IXUS ELPH"), (r"^Nikon$", r"^(COOLPIX|S\d{3,4}|P\d{3,4}|W\d{3})", "Coolpix"),
          (r"^Fujifilm$|^Fuji$", r"^(XP|F|Z|J|S)\d", "FinePix"), (r"^Olympus$", r"^TG-", "Tough"),
          (r"^Pentax$", r"^(WG|Optio)", "Optio")]


def series(brand, model, kind_word):
    for b, m, w in SERIES:
        if re.search(b, brand or "", re.I) and re.search(m, model or "", re.I) and w.lower() not in (kind_word or "").lower():
            return w
    return ""


ACC = [("Body only", "Body Only"), ("Box", "w/ Box"), ("Charger", "w/ Charger"), ("Manual", "w/ Manual"),
       ("Case", "w/ Case"), ("Strap", "w/ Strap"), ("Cap", "w/ Cap")]


def build(brand, model, kind_word, cond, cn, src=""):
    head = re.sub(r"\s+", " ", "%s %s %s %s" % (brand, model, series(brand, model, kind_word), kind_word)).strip()
    parts = [w for w in [cond_word(cond, cn, src)] if w]
    box = cn.get("box") or ""
    acc = [word for key, word in ACC if key in box and key != "Body only"]
    if "Body only" in box and not acc:
        acc = ["Body Only"]   # 付属品が何も無いときだけ（「本体のみ」と「充電器付き」が両方は書かない）
    parts += acc
    t = head
    for p in parts + ["From Japan"]:
        if p.lower() in t.lower():   # 同じ言葉を2回書かない（w/ Box … w/ Box など）
            continue
        if len(t) + 1 + len(p) <= 80:
            t += " " + p
    return t[:80]


COLORS = [("ブラック|黒", "Black"), ("ホワイト|白", "White"), ("シルバー|銀", "Silver"), ("ゴールド|金色", "Gold"), ("レッド|赤", "Red"),
          ("ブルー|青", "Blue"), ("ネイビー|紺", "Blue"), ("グリーン|緑", "Green"), ("イエロー|黄", "Yellow"), ("ピンク", "Pink"),
          ("オレンジ", "Orange"), ("ブラウン|茶", "Brown"), ("グレー|灰", "Gray"), ("パープル|紫", "Purple"), ("ベージュ", "Beige")]


def colors_in(t):
    """商品名の色（日本語・英語）"""
    import unicodedata
    t = unicodedata.normalize("NFKC", t or "")
    found = {en for rx, en in COLORS if re.search(rx, t)}
    found |= {en for _, en in COLORS if re.search(r"\b%s\b" % en, t, re.I)}
    return found


# 11/28 09:27 オーナー「仕入先で動作確認済みの商品は出品タイトルに必ず動作確認済みときさいして！」
# 仕入れ先が「動作確認済み」と書いた品（cond_note の func が Reported working）は、タイトルの状態の前に「Tested Working」を必ず入れる。
# 80文字を超えるときは、型番より後ろの特徴の言葉を後ろから外して入れる（ブランド・型番・状態・From Japan は残す）。
WORK = "Tested Working"
_TAILW = re.compile(r"^(.+?) ((?:(?:New|Used|Near Mint|Excellent|Good|Fair) )?(?:w/ \S+ |Body Only )*From Japan)$")


def is_working(cn, src_name=""):
    return bool((cn or {}).get("func", "").startswith("Reported working")) and not re.search(r"ジャンク|部品取り|動作未確認|動作不良|故障", src_name or "")


KEEP = re.compile(r"(?i)^(watch|watches|camera|cameras|lens|player|walkman|minidisc|recorder|pedal|effects?|reel|headphones?|earphones?|synthesizer|"
                  r"amplifier|amp|camcorder|speakers?|calculator|radio|receiver|turntable|keyboard|guitar|bass|mixer|microphone|binoculars|"
                  r"film|digital|compact|mirrorless|slr|dslr|chronograph|automatic|quartz|solar|macro)$")


def add_working(title):
    """状態の前に Tested Working（入らなければ Tested）。長いときは、種類の言葉（Watch・Camera など）を残して、特徴の言葉を後ろから外す"""
    t = re.sub(r"\s+", " ", title or "").strip()
    if re.search(r"\btested\b|\bworking\b", t, re.I):
        return t
    m = _TAILW.match(t)
    if m:
        head, tail = m.group(1).split(" "), m.group(2)
    elif t.endswith(" From Japan"):
        head, tail = t[:-len(" From Japan")].split(" "), "From Japan"
    else:
        head, tail = t.split(" "), ""
    for w in (WORK, "Tested"):
        h = list(head)
        while len(" ".join(h + [w] + ([tail] if tail else []))) > 80:
            idx = next((i for i in range(len(h) - 1, 1, -1) if not KEEP.match(h[i])), None)
            if idx is None:
                break
            h.pop(idx)
        out = " ".join(h + [w] + ([tail] if tail else []))
        if len(out) <= 80:
            return out
    return out[:80]


# 12/16 20:09 オーナー「今後無駄な言葉いれないで」：どの道で作ったタイトルも、出す直前にむだな言葉を外す。
WASTE_W = r"multicolou?r|rare|l@@k|nice|great|beautiful|awesome|amazing|wow|free shipping|fast shipping|fast ship|ships? fast|100% authentic|authentic|genuine|must have|1 unit|unit quantity|"\
          r"\w*\*[\w*]*[- ]?sama|\w*\d\w*[- ]sama|sama[- ](?:only|exclusive|reserved|dedicated)|reserved(?: for)?|exclusive for|dedicated listing|price (?:down|reduced|cut)|reduced|discount(?:ed)?|final price|"\
          r"coupon|sale|anonymous shipping|anonymous delivery|instant purchase(?: ok)?|immediate purchase(?: ok)?|buy it now ok|same[- ]day shipping|quick shipping"   # 12/19 07:11 オーナー「メルカリのー様など要らない名前ははぶいて！」


def no_waste(title):
    """むだな言葉を外す：①盛った言葉・色の Multicolor ②最後の From Japan のほかの「Japan」（Cheerful JAPAN! のような名前は残す）
    ③すぐとなりの同じ言葉のくり返し。商品の本当の名前（One Piece の One と Last One など、離れたくり返し）は残す。"""
    t = re.sub(r"\s+", " ", title or "").strip()
    # 12/19 07:17 オーナー「From Japanじゃなくて、Japanだけ入れて！」：最後が「Japan」のタイトルも、中では From Japan として扱い、最後に Japan だけにする
    t = re.sub(r"(?i)(?<!\bin)(?<!\bfrom)\s+japan$", " From Japan", t)
    t = re.sub(r"(?i)(?<![\w@])(%s)(?![\w@])" % WASTE_W, " ", t)
    m = re.search(r"(?i)\s+from japan$", t)
    if m:
        # 12/17 08:07 オーナー「それにして！」：タイトルに「Used」を入れない（状態は eBay がタイトルの下に別に出す）
        t = re.sub(r"(?<![\w-])Used(?![\w-])", " ", t[:m.start()]) + " From Japan"
        t = re.sub(r"\s+", " ", t).strip()
        m = re.search(r"(?i)\s+from japan$", t)
        head = re.sub(r"(?i)made in japan", "Made_in_Japan", t[:m.start()])
        head = re.sub(r"(?i)(?<![\w-])japan(?![\w!-])", " ", head).replace("Made_in_Japan", "Made in Japan")
        t = head + " From Japan"
    w = t.split()
    out = []
    for x in w:
        if out and out[-1].lower().strip(",.") == x.lower().strip(",.") and not re.fullmatch(r"[\d.]+", x):
            continue
        out.append(x)
    t = " ".join(out)
    t = re.sub(r"\s+([,.!])", r"\1", t)
    t = re.sub(r"\s+", " ", t).strip(" -,/")
    m = re.search(r"(?i)\s+from japan$", t)
    if m:   # 12/19 07:17：最後は「Japan」だけ（From は入れない）。80文字を超えるときは Japan の前の言葉を後ろから外す
        head = t[:m.start()]
        while len(head) + 6 > 80 and " " in head:
            head = head.rsplit(" ", 1)[0]
        if head.lower().endswith("made in japan"):
            return head[:80]
        return (head + " Japan")[:80]
    return t[:80]


# 12/19 07:11 オーナー「タイトルはメルカリから翻訳してもいいけど、売れるタイトルを作って！メルカリのー様など要らない名前ははぶいて！」（オーナーに変えると言われた）
# 仕入れ先（メルカリ・ラクマ・Yahoo!フリマ・店）の商品名から、品と関係ない言葉を外してから英語にする。
# 品の状態の言葉（未開封・美品・開封品・箱なし など）・作品名・キャラクター名は残す（fig_spec・cond_note が使うため、元の商品名は別に残す）。
_SRC_JUNK = re.compile(
    r"^\s*[【\[（(]?\s*\S{1,15}?(?<![仕模同王神殿皆客奥])(?:様|さま)\s*(?:専用|用)?\s*[】\]）)]?(?=\s|$|・|/|／)"   # 頭の「s*9様」「○○さま専用」
    r"|\S{0,15}?(?:様|さま|さん)\s*専用|専用\s*(?:出品|ページ|商品)|お取り?置き(?:中|品|商品)?"
    r"|[【\[](?:[^】\]]*?(?:値下|値引|SALE|セール|即購入|即決|即日|匿名|送料|最終|お得|クーポン|限定価格|大特価|お値打ち|プロフ|発送)[^】\]]*)[】\]]"
    r"|お?値下げ(?:しました|中|！+|!+)?|最終価格|最終値下げ|大幅値下げ|即購入(?:OK|可|大歓迎|歓迎)?|即決|即日発送|匿名配送|送料無料|送料込み?|"
    r"\d+円引き?(?:クーポン)?(?:対象)?|クーポン(?:利用|対象)?|コメントなし購入OK|購入前にコメント|プロフ(?:ィール)?必読|おまとめ(?:割|値引き)?|"
    r"『中古即納』|\{FIG\}|＜[^＞]{0,12}＞|\[\d+\]|\[\d{6,}\]|\(\d{8}\)|[★☆◆◇■□●○♪※]+|#\S+", re.I)


def clean_src(t):
    """仕入れ先の商品名から、出品者あての言葉（○○様専用・値下げ・即購入OK・匿名配送・送料無料・クーポン・管理番号・記号・ハッシュタグ）を外す。"""
    t = _SRC_JUNK.sub(" ", t or "")
    t = re.sub(r"^\s*[A-Za-z0-9 .&'()-]{2,30}\s+-\s+", "", t)   # ラクマの頭の「BANDAI - 」（メーカーは Gemini・fig_spec が商品名から読む）
    return re.sub(r"\s+", " ", t).strip(" 　-/・")
