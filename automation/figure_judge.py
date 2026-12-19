"""フィギュアの判定（12/14 18:22 オーナー「はい」）。figure_sweep が集めた候補（data/フィギュア/候補.json）を判定する。
1. 無料の Gemini（ai_fill.gemini・1回に まとめて聞く_品 ずつ）で、日本語の商品名を英語の検索の言葉にする：
   メーカー・シリーズ（Ichiban Kuji・Nendoroid・figma・S.H.Figuarts・POP UP PARADE など）・作品・キャラクター・賞（A賞）・番号、
   公式の品か・成人向けか・まとめ売りか。
2. eBay で検索し、シリーズ・キャラクター・賞・番号が全部タイトルに入っている競合だけを「同じ品」にする（2品未満なら出さない）。
3. 値段は今の決まりと同じ（judge.quote：最安−$1、届かなければ2番目の＋10%以内で利益の下限の値段・利益5%・1,500円）。
今はドライラン（data/フィギュア/判定.json の 本番 false）：出品せず、判定の一覧を data/判定/フィギュアの判定.json に書いて Discord に知らせる。"""
import urllib.parse
import collections, json, math, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (list_fee, ROOT, Ebay, EbayError, err_text, jst, load_json, save_json, notify, settings, timetable, cur_fx, read_ledger, save_ledger, now,
                    best_offer_terms, listing_limit_left, listing_limit_spend, listing_limit_stopped)
import judge, fig_box
ACC_ONLY = re.compile(r"本体なし|本体無し|本体は付属|本体別売|交換用|布製|ケースのみ|台座のみ|パーツのみ|箱のみ|空箱")
import title_make
from price_adjust import JUNK
from ai_fill import gemini

# 12/14 21:48 オーナー「小さくて軽いアニメ系も自動リサーチして」：KIND=goods でアニメの小さいグッズを判定する（はじめはドライランだけ）
KIND = os.environ.get("KIND") or "figure"
GOODS = KIND != "figure"   # グッズ・ゲーム・トレカは、出品の道を作るまでドライランだけ（12/15 06:51 オーナー「これらも全てリサーチに入れて」）
NAME = {"goods": "アニメグッズ", "game": "ゲーム", "card": "トレカ", "apparel": "アパレル", "manual": "手動の型番なし", "toy": "おもちゃと本"}.get(KIND, "フィギュア")
# 12/15 09:02 オーナー「はい」：手動で送った品のうち型番が読めない品（CD・本・服・グッズなど）は、Gemini で英語の名前にして同じ品と比べて出す
MANUAL = KIND == "manual"
# 12/17 12:11 オーナー「おもちゃの道を作る」「本・画集も探す」：KIND=toy（戦隊の DX おもちゃ・プラレール・本・画集）は、手動の型番なしと同じ見分け
# （Gemini の key_terms が全部タイトルにある品を同じ品・カテゴリは同じ品の競合から）。値付けは教科書どおり（見送りの線あり）。はじめはドライラン
MLIKE = MANUAL or KIND == "toy"
D = os.path.join(ROOT, "data", "手動", "型番なし") if MANUAL else os.path.join(ROOT, "data", NAME)
tt = timetable(NAME + "の判定") or {}
cfg = load_json(os.path.join(D, "判定.json"), {"本番": False})
OUTP = os.path.join(ROOT, "data", "判定", NAME + "の判定.json")
# 12/17 16:27 オーナー「試して」：楽天・Yahoo!ショッピングのフィギュアの試し（TRY_DIR）。いつもドライラン（出品しない）
SWD = D
TRY = os.environ.get("TRY_DIR", "").strip()
if TRY:
    D = os.path.join(ROOT, "data", TRY)
    cfg = {"本番": False}
    OUTP = os.path.join(ROOT, "data", "判定", TRY + "の判定.json")
MODELS = tt.get("モデル") or ["gemini-flash-latest", "gemini-flash-lite-latest", "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemma-3-27b-it", "gemma-3-12b-it"]
BATCH = int(tt.get("まとめて聞く_品", 20))
N = int(os.environ.get("TRY_N") or tt.get("1回の件数", 40))
# 12/19 20:40（AIのまちがい・25章⑤）：言葉の頭に \b が無く「Kimono Figure」を「no figure」、「Pilot」を「lot」と読んで、安い同じ品を外していた
BAD_EN = re.compile(r"\b(?:custom|bootleg|knock ?off|replica|repaint|fan ?made|unofficial|gk\b|garage kit|resin kit|lot\b|lot of|set of|bundle|"
                    r"box only|empty box|stand only|base only|no figure|parts only|broken|damaged|junk|for parts|keychain|acrylic|plush|"
                    r"poster|card\b|sticker|badge|t-?shirt|book\b|manga\b|dvd|blu-?ray|nsfw|adult|18\+|r18|cast ?off)", re.I)

PROMPT = """You convert Japanese flea-market titles of anime FIGURES into eBay US search keys.
For each item (### <id>), answer ONE line of JSON only, in the same order, like:
### <id>
{"official": true, "adult": false, "bundle": false, "maker": "Bandai Spirits", "line": "Ichiban Kuji", "series": "One Piece", "character": "Monkey D. Luffy", "key_character": "Luffy", "prize": "A", "number": "", "query": "Ichiban Kuji One Piece Luffy A Prize figure", "name_en": "Ichiban Kuji One Piece Monkey D. Luffy A Prize Figure"}
Rules:
- "line": the product line as sold on eBay (Ichiban Kuji, Nendoroid, figma, S.H.Figuarts, Figuarts ZERO, POP UP PARADE, Portrait.Of.Pirates, MASTERLISE, Grandista, DXF, Q posket, G.E.M., Look Up, Banpresto prize figure, scale figure, ...). "" if unknown.
- "key_character": the single most distinctive English word of the character name as eBay sellers write it (e.g. Luffy, Gojo, Rengoku, Miku). "" if unknown.
- "prize": the Ichiban Kuji prize letter only (A, B, Last One = "Last One"), else "". "number": Nendoroid/figma number digits only, else "".
- "kuji_title": for Ichiban Kuji (and other lottery prizes), the subtitle of that lottery in English as eBay sellers write it (e.g. "The Greatest Saiyan", "History of Law", "Emotional Stories", "Infinity Castle"), else "". Only if the title shows it.
- "official": false if the title suggests unofficial / bootleg / doujin / handmade / overseas copy. "adult": true for adult/R18/cast-off/ero items. "bundle": true for sets/lots/multiple figures.
- Use only what the title says; do not guess numbers or prizes.
Items:
"""
if KIND == "apparel":
    BAD_EN = re.compile(r"replica|fake|bootleg|inspired|custom|lot\b|lot of|bundle|bulk|wholesale|damaged|stain|hole|for parts|sneaker|shoe|boot|"
                        r"louis vuitton|chanel|hermes|gucci|prada|dior|balenciaga|supreme|nike|adidas|jordan|kids|toddler|baby", re.I)
    PROMPT = """You convert Japanese flea-market titles of CLOTHING (Japanese designer brands, official anime/character apparel, Japanese vintage) into eBay US search keys.
For each item (### <id>), answer ONE line of JSON only, in the same order, like:
### <id>
{"official": true, "adult": false, "bundle": false, "maker": "A Bathing Ape", "line": "", "series": "BAPE", "character": "", "key_character": "Shark", "prize": "", "number": "", "item_type": "Hoodie", "type_key": "hoodie", "brand_key": "bape", "size": "L", "department": "Men", "query": "BAPE Shark Hoodie", "name_en": "A Bathing Ape BAPE Shark Full Zip Hoodie"}
Rules:
- "maker": the brand as sold on eBay (A Bathing Ape, Comme des Garcons, Issey Miyake, Kapital, Neighborhood, WTAPS, Visvim, Undercover, Yohji Yamamoto, Momotaro Jeans, Evisu, ...). "brand_key": ONE lowercase word eBay titles always use for that brand (bape, garcons, miyake, kapital, neighborhood, wtaps, visvim, undercover, yohji, momotaro, evisu, ...). For anime apparel: the anime title word (e.g. "dragon ball" -> "dragon").
- "item_type": T-Shirt, Hoodie, Sweatshirt, Shirt, Jacket, Souvenir Jacket, Jeans, Pants, Cap, Scarf, ... "type_key": ONE lowercase word eBay titles use for it (shirt, hoodie, sweatshirt, jacket, jeans, pants, cap, ...).
- "key_character": the most distinctive word of the design/line/collab/character (Shark, Camo, Pleats, Homme Plisse, Goku, ...) or "" if none. "size": the size as written (S, M, L, XL, 1, 2, 3, 30, ...) or "". "department": Men, Women or Unisex Adult.
- "official": false for fake / replica / bootleg / unofficial character items. "bundle": true for sets/lots. "adult": true for adult items.
- Use only what the title says.
Items:
"""
elif KIND == "game":
    BAD_EN = re.compile(r"bootleg|repro|reproduction|custom|modded|mod\b|homebrew|unofficial|lot\b|lot of|bundle|box only|case only|manual only|empty|"
                        r"broken|damaged|junk|for parts|not working|card\b|guide|strategy|soundtrack|ost\b|poster|figure|amiibo", re.I)
    PROMPT = """You convert Japanese flea-market titles of VIDEO GAMES (software, handheld consoles, controllers and accessories) into eBay US search keys.
For each item (### <id>), answer ONE line of JSON only, in the same order, like:
### <id>
{"official": true, "adult": false, "bundle": false, "maker": "Nintendo", "line": "", "series": "Pokemon", "character": "", "key_character": "Emerald", "prize": "", "number": "", "platform": "Game Boy Advance", "platform_key": "gba", "item_type": "Game", "type_key": "game", "query": "Pokemon Emerald Game Boy Advance Japanese", "name_en": "Pokemon Emerald Version Game Boy Advance GBA Japanese"}
Rules:
- "platform": the console as eBay sellers write it (PS5, PS4, PS Vita, PSP, Nintendo Switch, 3DS, DS, Game Boy Advance, Game Boy Color, Game Boy, Super Famicom, Famicom, ...). "platform_key": ONE lowercase word or short code eBay titles use for it (ps5, ps4, vita, psp, switch, 3ds, ds, gba, gbc, famicom, ...).
- "item_type": Game, Console, Controller or Accessory. "type_key": game / console / controller / the most distinctive word for the accessory (camera, headset, ...).
- "key_character": the single most distinctive English word of the GAME TITLE (for a console or accessory: its model like CFI-ZEY1G, PSP-3000, or its colour/edition word). "series": the game series in English.
- "official": false for bootleg / repro / modded / custom. "bundle": true for sets/lots/multiple games. "adult": true for adult games.
- Use only what the title says.
Items:
"""
elif KIND == "card":
    BAD_EN = re.compile(r"proxy|custom|fan ?made|orica|unofficial|fake|reprint|lot\b|lot of|bundle|bulk|sleeve|playmat|deck box|binder|"
                        r"booster box|sealed box|case\b|pokemon|damaged|creased", re.I)
    PROMPT = """You convert Japanese flea-market titles of TRADING CARDS (One Piece Card Game, Yu-Gi-Oh!, Dragon Ball, Union Arena, Weiss Schwarz, Duel Masters, Digimon, ...; NOT Pokemon) into eBay US search keys.
For each item (### <id>), answer ONE line of JSON only, in the same order, like:
### <id>
{"official": true, "adult": false, "bundle": false, "maker": "Bandai", "line": "One Piece Card Game", "series": "One Piece", "character": "Monkey D. Luffy", "key_character": "Luffy", "prize": "", "number": "OP05-119", "rarity": "SEC", "item_type": "Card", "type_key": "card", "query": "OP05-119 Luffy SEC One Piece Card Game Japanese", "name_en": "One Piece Card Game OP05-119 Monkey D. Luffy SEC Japanese"}
Rules:
- "number": the card number exactly as printed (OP05-119, QCCU-JP001, BT1-111, ...). "" if the title has none.
- "rarity": the rarity code (SEC, SR, UR, QCSE, SP, P, ...) if written, else "". "key_character": the most distinctive English word of the card name.
- "official": false for proxy / orica / fake / fan made. "bundle": true for sets/lots/multiple cards. "adult": true for adult items. Pokemon cards: official false.
- Use only what the title says.
Items:
"""
elif MLIKE:
    BAD_EN = re.compile(r"bootleg|knock ?off|replica|fake|counterfeit|unofficial|proxy|nsfw|18\+|r18", re.I)
    PROMPT = """You convert Japanese marketplace listing titles (any kind of item: music CDs, records, books, clothing, toys, goods, electronics...) into eBay US search keys.
For each item (### <id>), answer ONE line of JSON only, in the same order, like:
### <id>
{"official": true, "adult": false, "bundle": false, "maker": "Epic Records Japan", "brand": "Epic Records", "item_type": "Music CD", "size_class": "small", "key_terms": ["Utada", "First Love"], "query": "Hikaru Utada First Love CD Japan obi", "name_en": "Hikaru Utada First Love CD Album with Obi Japan", "aspects": {"Artist": "Hikaru Utada", "Release Title": "First Love", "Format": "CD", "Genre": "Pop", "Release Year": "1999"}}
Rules:
- "key_terms": 1 to 3 short English words/codes that EVERY eBay listing of this exact item would have in its title (artist/brand surname, title words, catalog or model number). Most distinctive first.
- "query": the eBay search for this exact item. "name_en": an English eBay title (no condition words, no "From Japan").
- "item_type": what it is in English. "size_class": small (CD, DVD, book, card, small goods), medium (clothing, toy, small electronics), large (big or heavy items).
- "brand": the brand/label/publisher as eBay writes it, or "" if none. "aspects": eBay item specifics you are sure of from the title only (Artist, Release Title, Format, Author, Book Title, Language, Department, Size, Character, Franchise, Color, Type, ...).
- "official": false for bootleg / fake / unofficial copies. "adult": true for adult items. "bundle": true for sets/lots of different items.
- Use only what the title says; never guess.
Items:
"""
elif GOODS:
    BAD_EN = re.compile(r"custom|bootleg|knock ?off|replica|fan ?made|unofficial|lot\b|lot of|set of|bundle|complete set|box only|empty|"
                        r"broken|damaged|junk|for parts|figure|figurine|statue|nendoroid|figma|card\b|poster|t-?shirt|book\b|manga\b|dvd|blu-?ray|"
                        r"nsfw|adult|18\+|r18|cushion|pillow|dakimakura|tapestry|jumbo|big size|life size", re.I)
    PROMPT = PROMPT.replace("anime FIGURES", "small anime GOODS (acrylic stands, keychains, can badges, small plush mascots, rubber straps)").replace(
        '"number": "", ', '"number": "", "item_type": "Acrylic Stand", "type_key": "acrylic", ').replace(
        '- Use only what the title says', '- "item_type": the kind of goods in English as eBay sellers write it; "type_key": ONE lowercase word for it that eBay titles use '
        '(acrylic, keychain, badge, plush, strap, ...). "line": the goods line if any (Ichiban Kuji, Banpresto, Movic, ...), else "".\n- Use only what the title says')


GEMMA = [m for m in MODELS if m.startswith("gemma")]          # 12/19 09:16 オーナー「Gemini が戻ってないなら、普通に出品して」：
GEMINI_ONLY = [m for m in MODELS if not m.startswith("gemma")]  # Gemini が上限のときは、無料の別の枠の Gemma で英語にする（あとで Gemini で直す）


def ask(batch, models=None):
    # 12/19 07:11 オーナー「メルカリのー様など要らない名前ははぶいて！」：出品者あての言葉を外してから英語にする
    parts = PROMPT + "\n".join("### %s\n%s" % (c["id"], title_make.clean_src(c["title"])[:160]) for c in batch)
    txt, model = gemini(parts, None, None, models or MODELS)
    out, cur, buf = {}, None, []

    def _flush():
        if cur and cur not in out:   # 12/19：Gemma は JSON を何行かに分けて書くことがあるので、見出しから次の見出しまでをまとめて読む
            t = re.sub(r"```(?:json)?", "", "\n".join(buf)).strip()
            i, j = t.find("{"), t.rfind("}")
            if i >= 0 and j > i:
                try:
                    out[cur] = json.loads(t[i:j + 1])
                except Exception:
                    pass
    for line in (txt or "").splitlines():
        m = re.match(r"^\s*#+\s*(\S+)\s*$", line)
        if m:
            _flush()
            cur, buf = m.group(1), []
            continue
        if cur:
            buf.append(line)
    _flush()
    return out, model


# 12/16 08:34 オーナー「ここ間違ってないか確かめて」→「見分けを厳しくする」：似た別物（セット・まとめ・別のキャラクターとの組・ミニ版・
# 別のスケール・カード・キーホルダーなど）を同じ品として比べない。自分の品の名前に同じ言葉があるときだけ比べてよい
OTHERW = re.compile(r"\bset\b|\blot\b|bundle|complete|\bx\s?\d\b|\d\s?(?:pcs|pieces|figures|types)\b|gashapon|capsule|keychain|key chain|acrylic|"
                    r"\bmini\b|hand scale|nine scale|chibi|\bcard\b|poster|sticker|badge|\bsnow\b|&|\band\b|\bwith\b.*\bfigure\b.*\bfigure\b", re.I)


# 12/16 16:00（25章⑤・12/16 08:50 オーナー「最安値、似た商品はちゃんとチェックして！」）：形の言葉（超サイヤ人4・ギア5 など）が
# 自分の品と競合で食いちがうときは同じ品として比べない（超サイヤ人4の悟空を、ふつうの超サイヤ人の悟空と比べていた）
FORMS = [re.compile(x, re.I) for x in (r"super ?saiyan ?4|ssj ?4|\bss4\b", r"super ?saiyan ?3|ssj ?3|\bss3\b", r"super ?saiyan ?2|ssj ?2|\bss2\b",
                                        r"super ?saiyan ?god|\bssg(ss)?\b", r"ultra ?instinct", r"gear ?5|gear ?fifth", r"gear ?4|gear ?fourth",
                                        r"\bchibi\b|\bsd\b", r"\b(child|kid|young)\b")]


def other_item(t, g):
    own = " ".join(str(g.get(k) or "") for k in ("name_en", "query", "item_type", "type_key", "key_character", "series", "line", "prize")).lower()
    for f in FORMS:
        if bool(f.search(own)) != bool(f.search(t)):
            return True
    for m in OTHERW.finditer(t.lower()):
        w = m.group(0).strip()
        if w and w not in own:
            return True
    return False


# 12/16 08:42 オーナー「最安値、似た商品はちゃんとチェックして！」：ゲームの別の版（限定版・特別版・バグ修正版・ベスト版・
# 攻略本・サントラ・ケースだけなど）を同じ品として比べない（自分の品の名前に同じ言葉があるときだけ比べてよい）
EDW = re.compile(r"limited|special|deluxe|collector|premium|bug ver|dominator|\bbest\b|greatest hits|the best|\bdemo\b|sample|soundtrack|\bost\b|"
                 r"guide|strategy|artbook|art book|case only|manual only|box only|no game|\bdisc only\b|\bset\b|bundle|\blot\b", re.I)
GAME_STOP = {"the", "of", "and", "for", "game", "games", "japan", "japanese", "import", "ntsc", "used", "new", "edition", "version", "ver",
             "playstation", "nintendo", "sega", "sony", "software", "video", "with", "box", "manual", "cib", "complete"}


CIB_W = re.compile(r"\bcib\b|complete|(?<!no )(?<!without )\bbox(ed)?\b", re.I)
LOOSE_W = re.compile(r"cartridge only|cart only|\bloose\b|game only|disc only|no box|without box|soft only|cartridge & manual|\bcart\b", re.I)


def game_words(g):
    """ゲーム：タイトルを見分ける言葉（名前の中の3文字以上の言葉。機種・よくある言葉は外す）"""
    pk = (g.get("platform_key") or "").lower()
    ws = re.findall(r"[a-z0-9]{3,}", (g.get("query") or g.get("name_en") or "").lower())
    return [w for w in ws if w not in GAME_STOP and w != pk and not re.fullmatch(r"ps\d|psp|vita|sfc|nes|gba|gbc|3ds|nds", w)]


# 12/17 19:32 オーナー「はい」（25章⑤）：一番くじは、くじのシリーズ名（THE GREATEST SAIYAN・HISTORY OF LAW など）も競合のタイトルに
# ある品とだけ比べる（同じ「A賞 ゴジータ」でも別のくじは別の品。禰豆子のラストワン・ゴジータで別のくじと比べていた）
KUJI_STOP = {"the", "of", "and", "ichiban", "kuji", "prize", "figure", "vol", "ver", "version", "series", "edition", "anime", "with", "from"}


def kuji_words(g):
    return [w for w in re.findall(r"[a-z0-9]{3,}", str(g.get("kuji_title") or "").lower()) if w not in KUJI_STOP]


def kuji_ok(t, g):
    ws = kuji_words(g)
    if not ws:
        return True
    t = t.lower()
    return sum(1 for w in ws if w in t) >= (len(ws) if len(ws) <= 2 else len(ws) - 1)


# 12/18 20:12 オーナー「Gemini の無料の回数を早く使い切ら、普通の出品で出品して！Gininiが回復したら、修正するようにして！」
# Gemini が使えないときは、候補を見つけた「売れた語」の英語（data/フィギュア/売れた語の英語.json）で同じ品を見分ける。
# 仕入れ先の商品名に売れた語の言葉が全部あり、競合のタイトルに英語の言葉が全部ある品だけを同じ品とする（25章⑤⑩）。
FB_LINES = [(r"nendoroid", "Nendoroid", "Good Smile Company"), (r"figma", "figma", "Max Factory"), (r"s\.?h\.?\s?monsterarts", "S.H.MonsterArts", "Bandai"),
            (r"s\.?h\.?\s?figuarts", "S.H.Figuarts", "Bandai"), (r"figuarts zero", "Figuarts ZERO", "Bandai"), (r"ichiban kuji", "Ichiban Kuji", "Bandai Spirits"),
            (r"pop up parade", "Pop Up Parade", "Good Smile Company"), (r"revoltech", "Revoltech", "Kaiyodo"), (r"amazing yamaguchi", "Amazing Yamaguchi", "Kaiyodo"),
            (r"mafex", "MAFEX", "Medicom Toy"), (r"\brah\b", "RAH", "Medicom Toy"), (r"look up", "Look Up", "MegaHouse"), (r"portrait\.of\.pirates", "Portrait.Of.Pirates", "MegaHouse"),
            (r"g\.e\.m", "G.E.M.", "MegaHouse"), (r"soul of chogokin|chogokin", "Chogokin", "Bandai"), (r"luminasta", "Luminasta", "SEGA"),
            (r"\bsq\b|\bdxf\b|maximatic", "", "Banpresto"), (r"super action statue", "Super Action Statue", "Medicos"), (r"artfx", "ARTFX J", "Kotobukiya")]
FB_STOP = {"figure", "the", "of", "and", "ver", "version", "scale", "from", "japan", "prize", "premium", "a", "b", "c", "d", "e", "f", "g", "h"}


def _nz(x):
    return re.sub(r"[^a-z0-9ぁ-んァ-ヶ一-龠ー]", "", str(x).lower())


def fallback_g(c):
    if KIND != "figure":
        return None
    w = c.get("検索語") or ""
    fbm = load_json(os.path.join(ROOT, "data", "フィギュア", "売れた語の英語.json"), {}) or {}
    jt = _nz(title_make.clean_src(c.get("title", "")))   # 12/19 07:11 出品者あての言葉を外す
    ng = set(fbm.get("Geminiなしで使わない") or [])
    hit = lambda x: bool(x) and all(_nz(tok) in jt for tok in x.split() if _nz(tok))   # 仕入れ先の商品名に、売れた語の言葉が全部あるときだけ
    en = fbm.get("英語", {}).get(w)
    if not en or w in ng or not hit(w):
        # 12/19 09:16 オーナー「Gemini が戻ってないなら、普通に出品して」：広い語（一番くじ ヒロアカ など）で見つけた品は、
        # 言葉が全部商品名にある、もっとくわしい売れた語（一番くじ ヒロアカ 爆豪 B賞 など）の英語で見分ける（28章の売れた語の中だけ）
        best = sorted([k for k, v in (fbm.get("英語") or {}).items() if v and k not in ng and hit(k)], key=lambda k: -len(k.split()))
        if not best:
            return None
        w, en = best[0], fbm["英語"][best[0]]
        c["_fb_word"] = w
    lo = en.lower()
    line, maker = "", ""
    for rx, ln, mk in FB_LINES:
        if re.search(rx, lo):
            line, maker = ln, mk
            break
    pz = re.search(r"\b([A-H]|Last One) Prize\b", en, re.I)
    num = re.search(r"\b(\d{2,4}(?:-DX)?)\b", en) if re.search(r"nendoroid|figma|mafex|rah|revoltech|amazing yamaguchi", lo) else None
    must = [m for m in re.findall(r"[a-z0-9][a-z0-9\-/.]*", lo) if m not in FB_STOP and len(_nz(m)) >= 2]
    lt = set(re.findall(r"[a-z0-9]+", line.lower())) | {"ichiban", "kuji"}
    if len([m for m in must if not set(re.findall(r"[a-z0-9]+", m)) <= lt]) < 2:   # 作品・キャラクターの言葉が2つ以上ある語だけ（広い語は1品に決まらない）
        return None
    if line == "Ichiban Kuji" and not pz:   # 一番くじは賞まで分かる語だけ
        if len(set(re.findall(r"ラストワン|[A-HＡ-Ｈ]賞", c.get("title", "")))) > 1:   # 賞が2つ以上＝セットの疑い
            return None
        m = re.search(r"ラストワン|([A-HＡ-Ｈ])賞", c.get("title", ""))   # 12/19 09:16：英語に賞が無いときは、仕入れ先の商品名の賞を使う
        if not m:
            return None
        pz_s = "Last One" if m.group(0).startswith("ラストワン") else m.group(1).translate(str.maketrans("ＡＢＣＤＥＦＧＨ", "ABCDEFGH"))
        en = "%s %s Prize" % (en, pz_s)
        pz = re.search(r"\b([A-H]|Last One) Prize\b", en, re.I)
    if line in ("Nendoroid", "figma", "MAFEX", "RAH") and not num:   # 番号のある品は番号まで分かる語だけ
        return None
    return {"_fb": True, "name_en": en, "query": en, "line": line, "maker": maker, "number": num.group(1) if num else "",
            "prize": pz.group(1) if pz else "", "_must": must, "official": True}


VAR_LINE = re.compile(r"super premium|\bspm\b|myth cloth|cloth myth|figuarts zero|pop up parade|extra figure|grandista|\bdxf\b|"
                      r"world collectable|noodle stopper|frame (arms|music) girl|luminasta|trio-try-it|desktop cute|q ?posket|scale figure", re.I)
VW_STOP = {"figure", "figures", "japan", "japanese", "new", "used", "complete", "prize", "ichiban", "kuji", "scale", "ver", "version", "edition",
           "plastic", "model", "kit", "statue", "pvc", "anime", "official", "authentic", "spm", "the", "and", "of", "with", "from", "for",
           "bandai", "spirits", "banpresto", "sega", "furyu", "taito", "alter", "kotobukiya", "megahouse", "good", "smile", "company",
           "max", "factory", "kaiyodo", "medicos", "aniplex", "tamashii", "nations"}


def owner_usd(c):
    """12/19 20:54：出品候補でオーナーが決めた金額（円 → ドル。為替は値付けの為替）"""
    try:
        y = float(c.get("オーナーの値段_円") or 0)
        return round(y / cur_fx(), 2) if y > 0 else None
    except Exception:
        return None


def browse_both(eb, q, filt, limit=100, category=None):
    """12/19 16:20 オーナー「全部やって！」（最安値の点検 A）：関連の高い順（100品）に加えて、送り先アメリカの「安い順」（200品）も読んで合わせる。
    関連の高い順だけだと、安い同じ品が100品の外にあると見落とす（GFG-014631 など）。"""
    # 12/19 16:27 オーナー（教科書の最安値チェック）：「なるべく日本人セラーの商品を見る。他の国のセラーはほとんどライバルにならない」→ 出品の場所が日本の品だけと比べる
    if (timetable("フィギュアの判定") or {}).get("日本のセラーだけと比べる", True) and "itemLocationCountry" not in filt:
        filt = filt + ",itemLocationCountry:JP"
    items = eb.browse(q, filt, limit, category) if category else eb.browse(q, filt, limit)
    try:
        prm = {"q": q, "filter": filt, "limit": 200, "sort": "price"}
        if category:
            prm["category_ids"] = category
        eb.browse_n += 1
        _, j = eb.call("GET", "/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode(prm), kind="app",
                       headers={"X-EBAY-C-MARKETPLACE-ID": "EBAY_US", "X-EBAY-C-ENDUSERCTX": "contextualLocation=country=US,zip=10001"})
        seen = {it.get("itemId") for it in items}
        items = items + [it for it in j.get("itemSummaries", []) if it.get("itemId") not in seen]
    except Exception:
        pass
    return items


def version_words(g):
    """名前（name_en）から、作品・キャラクター・ライン・メーカー・決まった言葉を除いた「版の言葉」（God・Innocent・1/8 など）"""
    base = " ".join(str(g.get(k) or "") for k in ("series", "character", "key_character", "line", "maker")).lower()
    bw = set(re.findall(r"[a-z0-9]+", base))
    out = []
    for w in re.findall(r"\d+/\d+|[a-z][a-z0-9'.\-]*[a-z0-9]|\d+", str(g.get("name_en") or "").lower()):
        w = w.strip(".'-")
        if len(w) < 3 and not re.search(r"\d", w):
            continue
        if w in VW_STOP or w in bw or w in out:
            continue
        out.append(w)
    return out[:6]


CHAR_STOP = {"the", "and", "with", "ver", "version", "figure", "from", "japan", "color", "special", "edition", "form", "mode"}


def must_ok(t, g):
    # 12/19 16:20 オーナー「全部やって！」（最安値の点検 B）：「Last One Award Prize」「Ichibankuji」も同じ言葉として読む
    t = re.sub(r"(?i)\bichibankuji\b", "Ichiban Kuji", t)
    t = re.sub(r"(?i)\baward\s+prize\b|\baward\b", "Prize", t)
    if g.get("_fb"):   # Gemini なし：英語の言葉が全部タイトルにある品だけ（12/18 20:12）
        if other_item(t, g):
            return False
        tn = _nz(t)
        if g.get("prize") and not re.search(r"\b%s\s*prize\b|\bprize\s*%s\b" % ((re.escape(g["prize"].lower()),) * 2), t.lower()):
            return False
        return all(_nz(m) in tn for m in g["_must"])
    if not MLIKE and other_item(t, g):
        return False
    if KIND == "game":
        own = " ".join(str(g.get(k) or "") for k in ("name_en", "query", "key_character")).lower()
        if any(m.group(0).lower() not in own for m in EDW.finditer(t)):
            return False
        gw = game_words(g)
        if len(gw) < 2 and len((g.get("key_character") or "")) < 4:
            return False   # 「II」のような短い言葉だけでは同じソフトと決めない
        if gw and sum(1 for w in gw if w in t.lower()) < max(1, min(len(gw), 3) - (1 if len(gw) >= 4 else 0)):
            return False   # タイトルを見分ける言葉がそろわない品は別のソフト
    t = t.lower()
    if MLIKE:   # 手動の型番なし：Gemini が出した「同じ品なら必ずタイトルにある言葉」（1〜3語）が全部あれば同じ品
        ks = [k.lower() for k in (g.get("key_terms") or []) if str(k).strip()][:3]
        return bool(ks) and all(k in t for k in ks)
    if KIND == "apparel":   # アパレル：ブランドと服の種類（＋デザインの言葉があればそれも）がタイトルにあれば同じ品
        bk, tk, kc = (g.get("brand_key") or "").lower(), (g.get("type_key") or "").lower(), (g.get("key_character") or "").lower()
        if not bk or not tk or bk not in t or tk not in t:
            return False
        return not kc or all(w in t for w in kc.split()[:2])
    if KIND == "game":   # ゲーム：機種とタイトル（本体・周辺機器は型番）と種類がタイトルにあれば同じ品
        pk, kc = (g.get("platform_key") or "").lower(), (g.get("key_character") or "").lower()
        if not pk or not kc or kc not in t or not re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(pk), t):
            return False
        if (g.get("item_type") or "").lower() == "console" and "console" not in t and "system" not in t:
            return False
        return True
    if KIND == "card":   # トレカ：カードの番号（OP05-119 など）がタイトルにそのまま入っていれば同じ品。レアリティも書いてあれば合わせる
        num = (g.get("number") or "").lower()
        if not num or num not in t or (g.get("key_character") and g["key_character"].lower() not in t):
            return False
        rr = (g.get("rarity") or "").lower()
        return not rr or bool(re.search(r"(?<![a-z])%s(?![a-z])" % re.escape(rr), t))
    if GOODS:   # グッズ：キャラクターと種類（acrylic・keychain・badge・plush など）がタイトルにあれば同じ品。一番くじは賞も
        tk = (g.get("type_key") or "").lower()
        if not tk or tk not in t or not g.get("key_character") or g["key_character"].lower() not in t:
            return False
        if g.get("series") and not any(w.lower() in t for w in re.findall(r"[A-Za-z]{4,}", g["series"])[:3] or [g["series"]]):
            return False
        if "ichiban kuji" in (g.get("line") or "").lower():
            if not g.get("prize"):
                return False
            p = re.escape(g["prize"].lower())
            if not re.search(r"(prize\s*%s\b|\b%s\s*prize|\b%s賞)" % (p, p, p), t):
                return False
        return True
    ln = (g.get("line") or "").lower()
    # 番号のあるシリーズ（ねんどろいど・figma）は番号、一番くじは賞が無いと同じ品と決められない（別の番号・別の賞と比べてしまう）
    if re.search(r"nendoroid|figma", ln) and not g.get("number"):
        return False
    if "ichiban kuji" in ln and not g.get("prize"):
        return False
    generic = bool(re.fullmatch(r"(scale|extra|prize|complete|pvc)?\s*figure", ln.strip()))   # Gemini の広い「ライン」（scale figure など）は求めない
    if g.get("line") and not generic and not re.search(re.escape(g["line"].lower()).replace(r"\ ", r"[\s.\-]*"), t):
        return False
    vw = version_words(g)
    if vw and (generic or VAR_LINE.search(ln)) and not g.get("number") and not g.get("prize"):
        # 版が多いライン（SPM・聖闘士聖衣神話・Figuarts ZERO・スケールなど）は、名前の版の言葉（God Cloth・Innocent・1/8 など）も合わせる
        hit = sum(1 for w in vw if re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(w), t))
        if hit < (len(vw) if len(vw) <= 3 else (len(vw) + 1) // 2):
            return False
    if g.get("key_character") and g["key_character"].lower() not in t:
        return False
    # 12/19 18:12 オーナー「全てやって」（名前の見分けを厳しくする）：キャラクター名の言葉がそろわない品は同じ品と数えない
    # （「Dark Masked Saiyan」の key_character「Saiyan」だけで、ゴクウブラック・ゴテンクス・ブロリーまで同じ品にしていた）。
    # 3語以上の名前は1語欠けまで（Dark/Crimson/Red のような言いかえを許す）、2語以下は key_character で足りる
    cw = [w for w in re.findall(r"[a-z0-9]+", (g.get("character") or "").lower()) if len(w) >= 3 and w not in CHAR_STOP]
    if len(cw) >= 3:
        hit = sum(1 for w in cw if re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(w), t))
        if hit < len(cw) - 1:
            return False
    if g.get("prize"):
        p = re.escape(g["prize"].lower())
        if not re.search(r"(prize\s*%s\b|\b%s\s*prize|\b%s賞)" % (p, p, p), t):
            return False
    if g.get("number") and not re.search(r"(#|no\.?\s*|\b)%s\b" % re.escape(g["number"]), t):
        return False
    if not kuji_ok(t, g):
        return False
    return bool(g.get("line") or g.get("number")) and bool(g.get("key_character"))


FIG_BIG = re.compile(r"last ?one|ラストワン|ラスト賞|\bA賞|\ba prize|maximum|マキシマム|giant|ギガント|\bbig\b|ビッグ|jumbo|ジャンボ|特大|statue|deluxe|g\.e\.m|\bgem\b|portrait|p\.o\.p|masterlise|マスタライズ|premium|プレミアム|\bspm\b|pop up|ポップアップ", re.I)
FIG_SMALL = re.compile(r"noodle stopper|ぬーどるストッパー|s\.h\.figuarts|figuarts zero|フィギュアーツzero|\b[b-h] prize|[b-hＢ-Ｈ]賞|q ?posket|world collectable|ワーコレ|\bwcf\b", re.I)


def size_of(c, g):
    t = (c["title"] or "") + " " + (g.get("line") or "")
    if MLIKE:   # 手動の型番なし・おもちゃと本：大きさの区分で箱と重さ（付属品は judge.acc_pack で足す・23章）
        w, box = {"small": (400, "22x16x5"), "large": (2500, "45x35x25")}.get((g.get("size_class") or "").lower(), (1000, "30x25x12"))
        try:
            w, box, _ = judge.acc_pack(w, box, c.get("title", "") + " " + (c.get("説明") or "")[:1500])
        except Exception:
            pass
        return w, box
    if KIND == "apparel":   # アパレル：服の種類で箱と重さ
        ty = (g.get("type_key") or "").lower()
        if re.search(r"jacket|coat|parka", ty):
            return 1200, "40x30x10"
        if re.search(r"hoodie|sweat|knit|sweater|jeans|pants|denim", ty):
            return 800, "35x28x8"
        return 350, "30x25x4"
    if KIND == "card":   # トレカ：1枚（ローダーに入れて封筒・小さい箱）
        return 80, "15x11x2"
    if KIND == "game":   # ゲーム：携帯機の本体・周辺機器は少し大きい箱、ソフトは小さい箱
        return (700, "25x18x10") if (g.get("item_type") or "").lower() in ("console", "controller", "accessory") else (200, "20x15x4")
    if GOODS:   # 小さくて軽いグッズ：ぬいぐるみ・マスコットは少し大きい箱
        return (350, "25x20x12") if re.search(r"ぬいぐるみ|マスコット|plush", t + " " + (g.get("item_type") or ""), re.I) else (150, "18x13x4")
    if re.search(r"1/[4-8]|スケール|scale", t, re.I):
        return 1800, "45x32x30"
    # 12/16 11:40 オーナー「はい、OK」：説明に全高・箱の大きさがあればそれで箱を出す（fig_box）。
    # 小さめの種類（C〜H賞・ぬーどるストッパー・S.H.Figuarts・Figuarts ZERO・Qposket・ワーコレ）は 28x18x15。
    # ラストワン・A賞・G.E.M.・P.O.P・MASTERLISE・プレミアム・ギガント・BIG などは今までの箱のまま（少なく見積もらない・25章⑦）
    tt2 = t + " " + str(g.get("prize") or "") + " " + str(g.get("name_en") or "")
    try:
        b = fig_box.read_box(c.get("title", "") + " " + (c.get("説明") or ""))
    except Exception:
        b = None
    if b and not FIG_BIG.search(tt2):
        return b[0], b[1]
    if not FIG_BIG.search(tt2) and FIG_SMALL.search(tt2):
        return 900, "28x18x15"
    if re.search(r"ねんどろいど|nendoroid|figma|q ?posket|ちびきゅん|ワーコレ|wcf", t, re.I):
        return 500, "22x16x12"
    return 900, "32x22x18"


CAT = "261055"   # Figures & Statues（必ず入れる項目は Type。12/14 18:38 の下調べ）
HERE = os.path.dirname(os.path.abspath(__file__))


# 12/15 10:21 オーナー「漫画とゲームソフトは関税かからない！ゼロ」：ゲームソフト・漫画（コミック・漫画雑誌・本）は関税0（本体・周辺機器・おもちゃは今までどおり）
DUTY_FREE = re.compile(r"\b(video ?game|game cartridge|game software|game\b)|manga|comic|magazine|\bbook\b", re.I)
DUTY_NOT = re.compile(r"console|controller|accessor|attachment|adapter|headset|camera|tamagotchi|pendulum|digivice|figure|toy|watch|handheld system", re.I)


def duty_rate():
    """12/15 10:30 オーナー「教科書通り関税率一律にして！関税は変動が激しいから」：関税は品の種類で分けず、店の設定の一律の率（米国関税_売値に対する割合）"""
    v = (settings().get("値付けの式_第5章") or {}).get("米国関税_売値に対する割合")
    return float(v) if v is not None else 0.15


def duty_free(g):   # 12/15 10:21 の決めごと（ゲームソフト・漫画は0）は 10:30 にやめた（使わない）
    if KIND == "game":
        return (g.get("item_type") or "").lower() == "game"
    if MANUAL:
        t = "%s %s" % (g.get("item_type") or "", g.get("name_en") or "")
        return bool(DUTY_FREE.search(t)) and not DUTY_NOT.search(g.get("item_type") or "")
    return False


def _cw(g):
    return {w for w in re.findall(r"[a-z0-9]{3,}", (str(g.get("character") or "") + " " + str(g.get("key_character") or "")).lower())}


def same_fig(a, b):
    """12/17 19:36（25章⑤・AIのまちがい）：同じフィギュアの見分け。印（FIG:）はキャラクターの1語（Toru と Hagakure）がちがうと別の品になり、
    葉隠透の C賞を2品出していた。シリーズ・ライン・賞・番号が同じで、キャラクターの言葉が1つでも重なれば同じ品"""
    lo = lambda g, k: str(g.get(k) or "").lower().strip()
    if a.get("_fb") or b.get("_fb"):   # Gemini なしの品：英語の名前が同じなら同じ品
        return _nz(a.get("query") or a.get("name_en")) == _nz(b.get("query") or b.get("name_en"))
    if any(lo(a, k) != lo(b, k) for k in ("line", "series", "prize", "number")):
        return False
    if lo(a, "kuji_title") and lo(b, "kuji_title") and lo(a, "kuji_title") != lo(b, "kuji_title"):
        return False
    return bool(_cw(a) & _cw(b))


def loose_q(g):
    if g.get("_fb"):
        return g.get("query", "")
    """12/17 19:36：検索の言葉は、ライン・作品・キャラクター・賞・番号・くじのシリーズ名だけ（MASTERLISE・figure などの言葉を入れると、
    その言葉の無い安い同じ品が検索に出ず、最安を見落としていた）"""
    # 12/19 16:27 オーナー（教科書）：「キーワードはなるべく短く。多すぎると検索結果がうまく表示されない」→ 短い言葉で探し、安い順（送料込み）に並べて、
    # 同じ品かどうかは must_ok（作品・キャラ・賞・番号・版の言葉）で決める
    ln = str(g.get("line") or "")
    ch = str(g.get("key_character") or g.get("character") or "")
    ser = " ".join(re.findall(r"[A-Za-z0-9'!]+", str(g.get("series") or ""))[:2])
    if g.get("number") and re.search(r"nendoroid|figma|mafex|revoltech|s\.h\.", ln, re.I):
        ps = [ln, g.get("number"), ch]
    else:
        lw = "" if re.search(r"ichiban kuji|^\s*(scale|extra|prize|complete|pvc)?\s*figure\s*$", ln, re.I) else ln
        ps = [lw, ser, ch, ("Last One" if "last one" in str(g.get("prize") or "").lower() else ("%s Prize" % g["prize"]) if g.get("prize") else "")]
    seen, ws = set(), []
    for w in " ".join(str(x) for x in ps if x).split():
        if w.lower() not in seen:
            seen.add(w.lower()); ws.append(w)
    q = " ".join(ws)
    return q if len(q) >= 6 else g.get("query", "")


# 12/19 20:40（AIのまちがい・25章⑤）：言葉の頭に \b が無く「Kimono Figure」を「no figure」、「Pilot」を「lot」と読んで、安い同じ品を外していた
_LM_BAD = re.compile(r"\b(?:custom|bootleg|knock ?off|replica|repaint|fan ?made|unofficial|garage kit|resin|lot\b|lot of|set of|bundle|\bset\b|"
                     r"junk|broken|parts only|for parts|box only|empty box|no figure|acrylic|keychain|key chain|\bcard\b|tcg|union arena|weiss|"
                     r"badge|sticker|poster|towel|rubber|peg\b|adapter|socket|wig|cosplay|patch|novels?\b|amiibo|funko|code\b|charms?\b|mascot)", re.I)


def loose_market(eb, g, me, my_ids):
    """12/19 12:22 オーナー「1と2」：競合なしの品を、作品＋キャラクター＋賞のゆるい見分けで探し、同じ品のいちばん安い値段（送料込み）を返す。
    キャラクターの言葉と賞が全部タイトルにあり、カード・部品・セットなどの言葉が無い品だけ。見つからなければ None"""
    char = str(g.get("key_character") or g.get("character") or "")
    cw = [w for w in re.findall(r"[A-Za-z0-9]+", char) if len(w) >= 3][:2]
    if not cw:
        return None
    prize = str(g.get("prize") or "").strip()
    qs = [" ".join(x for x in [g.get("line") or "", g.get("series") or "", char, ("%s Prize" % prize) if prize else ""] if x),
          " ".join(x for x in [g.get("series") or "", char] if x)]
    best = None
    for q in qs:
        if len(q) < 6:
            continue
        try:
            items = browse_both(eb, q, "buyingOptions:{FIXED_PRICE}")
        except Exception:
            continue
        for it in items:
            t = it.get("title", "")
            if (it.get("seller") or {}).get("username", "").lower() == me or str(it.get("legacyItemId", "")) in my_ids:
                continue
            tl = t.lower()
            if not all(w.lower() in tl for w in cw) or _LM_BAD.search(t) or BAD_EN.search(t) or JUNK.search(t):
                continue
            if prize:
                if prize.lower().startswith("last"):
                    if not re.search(r"last ?one", t, re.I):
                        continue
                elif not re.search(r"\b%s ?prize\b|\bprize ?%s\b" % (re.escape(prize), re.escape(prize)), t, re.I):
                    continue
            if not re.search(r"figure|figurine|statue|masterlise|sofubi|clock|nendoroid|figma", t, re.I):
                continue
            p = float((it.get("price") or {}).get("value") or 0)
            so = it.get("shippingOptions") or []
            sh = float(so[0]["shippingCost"].get("value") or 0) if so and so[0].get("shippingCost") else 0.0
            if p and (best is None or p + sh < best["最安"]):
                best = {"最安": round(p + sh, 2), "タイトル": t, "id": it.get("legacyItemId")}
        if best:
            break
    return best


def new_min(eb, g, me, my_ids):
    """12/17 19:48 オーナー「はい」：同じ品の新品のいちばん安い値段（送料込み）。中古はこれより高くしない。見つからなければ None"""
    try:
        items = browse_both(eb, loose_q(g), "buyingOptions:{FIXED_PRICE},conditionIds:{1000|1500}")
    except Exception:
        return None
    best = None
    for it in items:
        t = it.get("title", "")
        if (it.get("seller") or {}).get("username", "").lower() == me or str(it.get("legacyItemId", "")) in my_ids:
            continue
        if BAD_EN.search(t) or JUNK.search(t) or not must_ok(t, g):
            continue
        p = float((it.get("price") or {}).get("value") or 0)
        so = it.get("shippingOptions") or []
        sh = float(so[0]["shippingCost"].get("value") or 0) if so and so[0].get("shippingCost") else 0.0
        if p and (best is None or p + sh < best):
            best = round(p + sh, 2)
    return best


def fig_key(g):
    if g.get("_fb"):
        return "fb|" + _nz(g.get("query", ""))
    return "|".join(x.lower() for x in (g.get("line", ""), g.get("number", ""), g.get("series", ""), g.get("key_character", ""), g.get("prize", "")))


def next_sku():
    p = os.path.join(ROOT, "data", "判定", "SKUの番号.json")
    d = load_json(p, {"n": 0})
    d["n"] = int(d["n"]) + 1
    save_json(p, d)
    return ("GMN-%06d" if MANUAL else "GTY-%06d" if KIND == "toy" else "GAP-%06d" if KIND == "apparel" else "GFG-%06d") % d["n"]


def esc(x):
    return str(x).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def make_title(g, cond):
    base = re.sub(r"\s+", " ", (g.get("name_en") or "").replace("\u3000", " ")).strip()
    if "figure" not in base.lower():
        base += " Figure"
    tail = " New From Japan" if cond < 3000 else " From Japan"   # 12/17 08:07：タイトルに Used を書かない
    if len(base) + len(tail) > 80:
        base = base[: 80 - len(tail)].rsplit(" ", 1)[0]
    return base + tail


CLEAR_NUM = re.compile(r"nendoroid|figma|mafex|revoltech|\brah\b|real action heroes", re.I)
CLEAR_LINE = re.compile(r"s\.?h\.?\s*figuarts(?!\s*zero)|s\.?h\.?\s*monsterarts|super action statue|soul of chogokin|chogokin|metal robot|d-arts", re.I)


def fig_clear(g, r):
    """12/19 18:49（B）：自動で出してよい「見分けがはっきりした品」。番号で決まるライン（ねんどろいど・figma・MAFEX・リボルテックなど）は番号があること、
    ほかは決まったライン（S.H.Figuarts・MonsterArts・超像可動・超合金魂など）とキャラクターがあること。どちらも同じ品の競合が2品以上あること（相場を見て値付けした品だけ）"""
    ln = str(g.get("line") or "")
    if int(r.get("競合の数") or 0) < 2:
        return False
    if CLEAR_NUM.search(ln):
        return bool(g.get("number"))
    return bool(CLEAR_LINE.search(ln) and g.get("key_character"))


def list_figure(eb, loc, c, r, g, cond, price, fp, ship, w, box, d):
    """フィギュアを1品出す（bulk_list.build・list_one を使う）。返事：(sku, listingId, offerId, title)"""
    from bulk_list import build, list_one
    import cond_note
    sku = next_sku()
    title = make_title(g, cond)
    try:   # 12/16 17:49 オーナー「はい」：メーカー名・Figure・同じ品の競合の半分以上が使う言葉を足して80文字に近づける（21章・fig_title）
        import fig_title
        import fig_spec   # 12/16 22:51 オーナー「すべていれて！今後の出品もこうのようにして！」：仕入れ先の状態・メーカー・スケール・材質・大きさ・年を先に入れる
        title = fig_spec.apply(title, fig_spec.spec(c.get("title", ""), c.get("説明", "")))[0]
        title = fig_title.fill(title, g, r.get("競合") or [])[0]
    except Exception:
        pass
    try:   # 12/19 07:21 オーナー「今後もこのような並びでタイトル決めて、出品していって！ルールブックに入れて！」（21章）：
        # メーカー → 一番くじ・Nendoroid・figma など → 作品（くじの名前まで）→ 賞 → キャラクター → MASTERLISE など → Figure → 状態 → Japan
        import title_shape
        title = title_shape.shape(title, g, c.get("title", ""), style="chara")[0]
    except Exception:
        pass
    for k in (g.get("line"), g.get("key_character")):   # 英語の名前に、シリーズとキャラクターが入っているか（同じ品の見分けに使った言葉）
        if k and k.lower() not in title.lower():
            raise RuntimeError("タイトルにシリーズかキャラクターが入らない（%s）" % k)
    photos = [u for u in c.get("photos") or [] if str(u).startswith("https://")][:24]
    try:
        import photo_bright   # 11/22 11:13 オーナー「教科書に合わせて」：出品前に写真の明るさを補正
        b = photo_bright.brighten_all(photos, eb, sku, (timetable("判定と出品") or {}).get("写真の補正") or {})
        photos = b or photos
    except Exception:
        pass
    try:
        cn = cond_note.notes(cond_note.source_text(c), c.get("title", ""))
    except Exception:
        cn = {"notes": [], "func": "", "box": ""}
    html = open(os.path.join(HERE, "desc_template.html"), encoding="utf-8").read()
    brand = g.get("maker") or "Japan"
    model = " ".join(x for x in (g.get("line"), g.get("number") and "#" + g["number"]) if x) or (g.get("line") or "Figure")
    html = (html.replace("{{TITLE}}", esc(title)).replace("{{BRAND}}", esc(brand)).replace("{{MODEL}}", esc(model))
            .replace("{{COND}}", "New" if cond < 3000 else "Used").replace("{{FUNC}}", "New item." if cond < 3000 else "Display item. Please check the photos.")
            .replace("{{NOTES}}", esc("; ".join(cn["notes"])) if cn.get("notes") else "Please check the photos.")
            .replace("{{INCLUDED}}", esc(cn["box"]) if cn.get("box") else "Only the items in the photos"))
    p10 = load_json(os.path.join(ROOT, "data", "判定", "発送10日のポリシー.json"), {}).get("id") or "327189638011"
    asp = [["Type", "Figure"], ["Brand", brand]]
    for k, v in (("Franchise", g.get("series")), ("Character", g.get("character")), ("Model", model if g.get("number") else "")):
        if v:
            asp.append([k, v])
    l, wd, h = sorted([float(x) for x in box.split("x")], reverse=True)
    pl = {"sku": sku, "title": title_make.no_waste(title), "description": html, "categoryId": CAT, "conditionId": cond, "aspects": asp, "imageUrls": photos,
          "quantity": 1, "price": price, "ean": "",
          "policies": {"fulfillment": p10, "payment": "318927569011", "returns": "318925133011"},
          "pkg": {"weightG": w, "lengthCm": l, "widthCm": wd, "heightCm": h}}
    if cond >= 3000:
        pl["conditionDescription"] = ("Used. " + (" ".join(x.rstrip(".") + "." for x in cn.get("notes") or []) + " " if cn.get("notes") else "") +
                                      (" Included: %s." % cn["box"] if cn.get("box") else "") + " Please judge from the photos.")[:1000]
    pl["bestOffer"] = best_offer_terms({"為替": d["fx"], "手数料率": d["fee"], "関税率": d["duty"], "仕入値(円)": d["cost"], "出品時の海外送料(円)": ship,
                                        "固定費(円)": 0, "国内送料(円)": d["dom"]}, settings(), price, fp=fp)
    item, offer, why = build(pl, loc)
    if not item:
        raise RuntimeError(why)
    lid, oid = list_one(eb, pl, item, offer)
    return sku, lid, oid, title


def list_manual(eb, loc, c, r, g, cond, price, fp, ship, w, box, d, cat):
    """手動の型番なしの品を1品出す。カテゴリ：同じ品の競合でいちばん多いカテゴリ（無ければ eBay のカテゴリの提案）。
    必ず入れる項目は Gemini の値（タイトルから読めた値）→ 無ければ Does not apply（13 12/13 09:46：必ず要る欄だけ）。"""
    from bulk_list import build, list_one
    from judge_list_rules import allowed_conds, fit_cond
    import cond_note, urllib.parse
    if not cat:
        _, sg = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_category_suggestions?q=" + urllib.parse.quote(g.get("query") or g.get("name_en") or ""))
        cat = str(((sg.get("categorySuggestions") or [{}])[0].get("category") or {}).get("categoryId") or "")
    if not cat:
        raise RuntimeError("カテゴリが決められない")
    cond = fit_cond(cond, allowed_conds(eb, cat))
    r["_cond"] = cond
    _, meta = eb.call("GET", "/commerce/taxonomy/v1/category_tree/0/get_item_aspects_for_category?category_id=" + cat)
    have = {str(k).lower(): str(v) for k, v in (g.get("aspects") or {}).items() if str(v).strip()}
    brand = g.get("brand") or g.get("maker") or ""
    asp = []
    for a in meta.get("aspects") or []:
        n = a.get("localizedAspectName", "")
        con = a.get("aspectConstraint") or {}
        vals = [v.get("localizedValue") for v in a.get("aspectValues") or []]
        v = have.get(n.lower()) or (brand if n.lower() == "brand" else "")
        if v and con.get("aspectMode") == "SELECTION_ONLY" and vals and v not in vals:
            v = next((x for x in vals if x.lower() == v.lower()), "")
        if not v and con.get("aspectRequired"):
            v = "Unbranded" if n.lower() == "brand" and ("Unbranded" in vals or not vals) else ("Does not apply" if ("Does not apply" in vals or con.get("aspectMode") != "SELECTION_ONLY") else "")
            if not v:
                raise RuntimeError("必ず入れる項目「%s」が分からない" % n)
        if v:
            asp.append([n, v])
    sku = next_sku()
    tail = " New From Japan" if cond < 3000 else " From Japan"   # 12/17 08:07：タイトルに Used を書かない
    base = re.sub(r"\s+", " ", (g.get("name_en") or "")).strip()
    if len(base) + len(tail) > 80:
        base = base[: 80 - len(tail)].rsplit(" ", 1)[0]
    title = base + tail
    try:   # 12/16 22:51 オーナー「すべていれて！今後の出品もこうのようにして！」：仕入れ先に書いてある状態・メーカー・スケール・材質・大きさ・年を入れる（fig_spec）
        import fig_spec
        title = fig_spec.apply(title, fig_spec.spec(c.get("title", ""), c.get("説明", "")))[0]
    except Exception:
        pass
    try:   # 12/19 07:21 オーナー「今後もこのような並びでタイトル決めて」（21章・作品名が読めない品は並べ直さない）
        import title_shape
        title = title_shape.shape(title, g, c.get("title", ""), style="chara")[0]
    except Exception:
        pass
    photos = [str(u).replace("&amp;", "&").replace(";", "%3B") for u in c.get("photos") or [] if str(u).startswith("https://")]   # eBay は写真のアドレスの「;」を受け付けない
    m0 = re.search(r"/users/([0-9a-f]+)/i-img\d+x\d+-(\d{13})", photos[0]) if photos else None
    if m0:   # Yahoo!フリマ・ヤフオク：ページの中のほかの品の写真を使わない（同じ出品者・同じ出品の時刻の写真だけ）
        photos = [u for u in photos if "/users/%s/" % m0.group(1) in u and "-%s" % m0.group(2) in u and "auc-pctr" not in u]
    keep, tot = [], 0
    for u in photos:   # 1本500文字まで・合わせて3,900文字まで（eBay の決まり）
        if len(u) <= 500 and tot + len(u) <= 3900 and len(keep) < 24:
            keep.append(u); tot += len(u)
    photos = keep
    if len(photos) < 1:
        raise RuntimeError("写真が無い")
    try:
        import photo_bright
        b = photo_bright.brighten_all(photos, eb, sku, (timetable("判定と出品") or {}).get("写真の補正") or {})
        photos = b or photos
    except Exception:
        pass
    try:
        cn = cond_note.notes(cond_note.source_text(c), c.get("title", ""))
    except Exception:
        cn = {"notes": [], "func": "", "box": ""}
    html = open(os.path.join(HERE, "desc_template.html"), encoding="utf-8").read()
    html = (html.replace("{{TITLE}}", esc(title)).replace("{{BRAND}}", esc(brand or "-")).replace("{{MODEL}}", esc(g.get("item_type") or "-"))
            .replace("{{COND}}", "New" if cond < 3000 else "Used").replace("{{FUNC}}", "New item." if cond < 3000 else "Please check the photos.")
            .replace("{{NOTES}}", esc("; ".join(cn["notes"])) if cn.get("notes") else "Please check the photos.")
            .replace("{{INCLUDED}}", esc(cn["box"]) if cn.get("box") else "Only the items in the photos"))
    p10 = load_json(os.path.join(ROOT, "data", "判定", "発送10日のポリシー.json"), {}).get("id") or "327189638011"
    l, wd, h = sorted([float(x) for x in box.split("x")], reverse=True)
    pl = {"sku": sku, "title": title_make.no_waste(title), "description": html, "categoryId": cat, "conditionId": cond, "aspects": asp, "imageUrls": photos,
          "quantity": 1, "price": price, "ean": "",
          "policies": {"fulfillment": p10, "payment": "318927569011", "returns": "318925133011"},
          "pkg": {"weightG": w, "lengthCm": l, "widthCm": wd, "heightCm": h}}
    if cond >= 3000:
        pl["conditionDescription"] = ("Used. " + (" ".join(x.rstrip(".") + "." for x in cn.get("notes") or []) + " " if cn.get("notes") else "") +
                                      (" Included: %s." % cn["box"] if cn.get("box") else "") + " Please judge from the photos.")[:1000]
    pl["bestOffer"] = best_offer_terms({"為替": d["fx"], "手数料率": d["fee"], "関税率": d["duty"], "仕入値(円)": d["cost"], "出品時の海外送料(円)": ship,
                                        "固定費(円)": 0, "国内送料(円)": d["dom"]}, settings(), price, fp=fp)
    item, offer, why = build(pl, loc)
    if not item:
        raise RuntimeError(why)
    lid, oid = list_one(eb, pl, item, offer)
    return sku, lid, oid, title


def fix_fb():
    """12/18 20:12 オーナー「Gininiが回復したら、修正するようにして！」：Gemini なしで出した品を、Gemini が戻ったら聞き直し、
    英語の見分け（出品の英語.json）を入れかえ、タイトルを出品の編集の「タイトルの直し」で直す。Gemini が使えたら True"""
    fq = os.path.join(ROOT, "data", "フィギュア", "Geminiで直す.json")
    fd = load_json(fq, {}) or {}
    led = {r["SKU"]: r for r in read_ledger()}
    fd = {k: v for k, v in fd.items() if (led.get(k) or {}).get("状態") == "出品中"}
    if not fd:
        save_json(fq, fd)
        return None
    items = list(fd.items())[:BATCH]
    try:
        ans, _ = ask([{"id": k, "title": v["title"]} for k, v in items], GEMINI_ONLY)
    except Exception as e:
        print("Gemini で直す：まだ使えない", str(e)[:120])
        return False
    mp = os.path.join(ROOT, "data", "フィギュア", "出品の英語.json")
    mm = load_json(mp, {}) or {}
    ep = os.path.join(ROOT, "data", "手動", "編集待ち.json")
    jobs = load_json(ep, []) or []
    n = 0
    for sku, v in items:
        g = ans.get(sku)
        if not g or not (g.get("line") or g.get("number")) or not g.get("key_character"):
            continue
        title = make_title(g, int(v.get("cond") or 3000))
        try:
            import fig_spec
            title = fig_spec.apply(title, fig_spec.spec(v.get("title", ""), v.get("説明", "")))[0]
        except Exception:
            pass
        try:   # 12/19 07:21 オーナー「今後もこのような並びでタイトル決めて」（21章）
            import title_shape
            title = title_shape.shape(title, g, v.get("title", ""), style="chara")[0]
        except Exception:
            pass
        title = title_make.no_waste(title)
        if not all(k.lower() in title.lower() for k in (g.get("line"), g.get("key_character")) if k):
            continue
        mm.setdefault(sku, {})["英語"] = g
        if title.strip() != (v.get("前のタイトル") or "").strip():
            jobs.append({"SKU": sku, "種類": "タイトルの直し", "タイトル": title, "理由": "Gemini が戻ったので直す（12/18 20:12）"})
        fd.pop(sku, None)
        n += 1
    save_json(mp, mm)
    save_json(ep, jobs)
    save_json(fq, fd)
    print("Gemini で直す：%d品（残り %d品）" % (n, len(fd)))
    return True


def main():
    s = settings()
    qs = {"floorYen": 1500, "floorRate": 0.05, "tol": 0.30, "high": 100, "overMax": 1.4}
    qs.update(s.get("判定", {}).get("値付け", {}))
    me = s.get("店", {}).get("セラー名", "").lower()
    my_ids = {r.get("eBayの出品ID") for r in read_ledger()}
    st_tbl = load_json(os.path.join(ROOT, "data", "判定", "送料表.json"), {}).get("FedEx") or {}
    done = load_json(os.path.join(D, "判定済み.json"), {})
    import glob as _glob  # 12/17 14:54 地引網を何本かで同時に回すので、候補.json・候補_2.json … を全部読む（同じ品は1回）
    _cs = {}
    for _f in sorted(_glob.glob(os.path.join(D, "候補*.json"))):
        for c in load_json(_f, []) or []:
            if c.get("id") and c["id"] not in done and c["id"] not in _cs:
                _cs[c["id"]] = c
    cands = sorted(_cs.values(), key=lambda c: -c.get("t", 0))
    # 12/17 11:27 オーナー「勝手に推測して、売れそうな型番自動リサーチ禁止！」：オーナーが送った売れた品の言葉で見つけた候補だけ判定する（手動の品は別）
    if not MANUAL and (tt.get("売れた語だけ", True)):
        _sw = set((load_json(os.path.join(SWD, "売れた検索語.json"), {}) or {}).get("語") or [])
        _sw |= set((load_json(os.path.join(SWD, "売れた語から作った語.json"), {}) or {}).get("語") or [])   # 12/18 21:37
        _sw -= set(((load_json(os.path.join(SWD, "休ませる言葉.json"), {}) or {}).get("休み") or {}).keys())  # 12/17 13:53 休ませた言葉は判定しない
        cands = [c for c in cands if c.get("検索語") in _sw]
        # 12/18 22:49 オーナー「出品はちゃんと売れてる型番、商品名から出てることをちゃんと確認してから、出品して！」：
        # 売れた言葉の大事な言葉（作品・キャラクター・番号・賞）が全部、仕入れ先の商品名にある品だけ判定する（sold_match）
        import sold_match
        _n0 = len(cands)
        cands = [c for c in cands if sold_match.ok(c.get("検索語"), c.get("title", "")) and not sold_match.other_kind(c.get("検索語"), c.get("title", ""))]
        print("売れた言葉と別の品として外した候補", _n0 - len(cands))
    # 12/19 07:07 オーナー「C」（オーナーに変えると言われた）：「〜様専用」「お取り置き」の出品は、ほかの人が買えないので判定しない
    from judge_list_rules import reserved as _rsv
    cands = [c for c in cands if not _rsv(c.get("title", ""), c.get("説明", ""))]
    cands = cands[:N]
    if not cands:
        print("候補なし"); return 0
    eb = Ebay()
    live = bool(cfg.get("本番"))
    loc = ""
    if live:
        from bulk_list import location_key
        loc = location_key(eb, s)
    # 12/16 08:34 オーナー「ここ間違ってないか確かめて」で見つけた AIのまちがい：同じフィギュアの見分けの印（FIG:…）に空白が入っていて、
    # 最初の空白までしか読めず（例「ichiban」）、同じフィギュアを2品出していた。印の最後まで読む
    live_keys = {m.group(1).strip() for r in read_ledger() if r.get("状態") == "出品中" for m in [re.search(r"FIG:(.+?)\)?\s*$", r.get("メモ") or "")] if m}
    live_keys = {k.rstrip(")") for k in live_keys}
    _mm = load_json(os.path.join(ROOT, "data", "フィギュア", "出品の英語.json"), {}) or {}
    live_gs = [(_mm.get(r["SKU"]) or {}).get("英語") or {} for r in read_ledger() if r.get("状態") == "出品中" and r.get("SKU") in _mm]
    rows, listed = [], []
    shop_n = [0]   # この回に出した楽天・Yahoo!ショッピングの品の数
    res, model = [], ""
    gem_down = False
    if KIND == "figure" and not TRY and live:
        gem_down = fix_fb() is False
    for i in range(0, len(cands), BATCH):
        grp = cands[i:i + BATCH]
        ans = None
        for tries in range((1 if (GEMMA and tt.get("Gemmaを使う", True)) else 0) if gem_down else 3):   # Gemini が時間切れのときは、少し待って3回まで（Gemini が上限なら Gemma で1回）
            try:
                if gem_down and not tt.get("Gemmaを使う", True):
                    raise RuntimeError("Gemini が上限・Gemma は使わない（12/19 11:25 オーナー「今は普通の出品して」）")
                if gem_down and GEMMA:
                    # 12/19 オーナー「出品まだ止まってる？」：Gemma は遅く、10品まとめると時間切れになるので3品ずつ聞く
                    ans, model = {}, ""
                    for j in range(0, len(grp), 3):
                        try:
                            a_, model = ask(grp[j:j + 3], GEMMA)
                            ans.update(a_)
                        except Exception as e2:
                            print("Gemma に聞けなかった：", str(e2)[:160])
                    if not ans:
                        raise RuntimeError("Gemma で1品も答えが無い")
                else:
                    ans, model = ask(grp, None)
                if str(model).startswith("gemma"):   # Gemma で英語にした品は、Gemini が戻ったら聞き直す
                    for v in ans.values():
                        v["_gemma"] = True
                break
            except Exception as e:
                print("Gemini に聞けなかった（%d回目）：" % (tries + 1), str(e)[:200])
                time.sleep(20)
        if ans is None:
            if KIND != "figure" or not tt.get("Geminiなしでも出す", True):
                break
            gem_down = True   # 12/18 20:12：Gemini が使えない回は、売れた語の英語で判定して出す（あとで Gemini が戻ったら直す）
            model = "Geminiなし（売れた語の英語）"
            ans = {c["id"]: fallback_g(c) for c in grp}
            ans = {k: v for k, v in ans.items() if v}
        for c in grp:
            g = ans.get(c["id"])
            r = {"id": c["id"], "url": c["url"], "仕入値": c["price"], "商品名": c["title"][:80], "英語": g or {}, "検索語": c.get("検索語") or ""}
            try:   # 12/19 18:17 オーナー「Aやってみよう！」：オーナーが最安値を見る eBay の検索（教科書：短い言葉・価格＋送料の安い順・発送元が日本）
                _q = (loose_q(g) if KIND == "figure" else (g or {}).get("query")) or c["title"][:40]
                r["eBay検索"] = "https://www.ebay.com/sch/i.html?" + urllib.parse.urlencode({"_nkw": _q, "LH_BIN": 1, "_sop": 15, "LH_PrefLoc": 99, "_salic": 104, "LH_LocatedIn": 1})
            except Exception:
                pass
            if KIND == "apparel" and re.search(r"時計|ウォッチ|watch|クロック", c["title"] + " " + str((g or {}).get("name_en", "")), re.I):
                r.update(結論="見送り", 理由="時計（12/15 08:34 カメラ・時計は出さない）"); res.append(r); continue
            if not g:
                r.update(結論="あとで", 理由="Gemini の答えに無かった" if not gem_down else "Gemini が使えない（売れた語で見分けられない品は Gemini が戻ってから）"); res.append(r); continue
            if g.get("official") is False or g.get("adult") or g.get("bundle"):
                r.update(結論="見送り", 理由="非公式・成人向け・まとめ売りの疑い（Gemini）")
            elif MLIKE and not (g.get("query") and g.get("key_terms")):
                r.update(結論="見送り", 理由="英語の名前が作れない（同じ品と比べられない）")
            elif not MLIKE and not (g.get("query") and (g.get("key_character") or KIND == "apparel") and ({"card": g.get("number"), "game": g.get("platform_key"), "apparel": g.get("brand_key")}.get(KIND, g.get("type_key")) if GOODS else (g.get("line") or g.get("number")))):
                r.update(結論="見送り", 理由="シリーズかキャラクターが読めない（同じ品と比べられない）")
            else:
                cond = judge.cond_of(c["title"]) or 3000
                filt = "buyingOptions:{FIXED_PRICE},conditionIds:{%s}" % ("1000|1500" if cond < 3000 else "3000|4000|5000|6000")
                q = loose_q(g) if KIND == "figure" else g["query"]
                if KIND == "game":   # 12/16 11:40：検索の言葉から box・manual・CIB を外す（箱つきの品ばかり返ってくるのを防ぐ）
                    q = re.sub(r"\s+", " ", re.sub(r"\b(box(ed)?|manual|cib|complete|in|with|w/)\b", " ", q, flags=re.I)).strip() or g["query"]
                try:
                    items = browse_both(eb, q, filt)
                except EbayError as e:
                    r.update(結論="エラー", 理由=err_text(e)[:200]); res.append(r)
                    if e.status == 429:
                        break
                    continue
                comps, cats = [], []
                # 12/16 11:35（25章④⑤・AIのまちがい）：ゲームは箱つき（CIB）と箱なし（ソフトだけ・説明書だけ付き）を同じ品として比べない
                g["_cib"] = bool(re.search(r"箱", c["title"]) and not re.search(r"箱(なし|無し|無|欠品)", c["title"])) if KIND == "game" else None
                for it in items:
                    t = it.get("title", "")
                    if KIND == "game" and not g["_cib"] and CIB_W.search(t):
                        continue
                    if KIND == "game" and g["_cib"] and LOOSE_W.search(t):
                        continue
                    if (it.get("seller") or {}).get("username", "").lower() == me or str(it.get("legacyItemId", "")) in my_ids:
                        continue
                    if BAD_EN.search(t) or JUNK.search(t) or not must_ok(t, g):
                        continue
                    p = float((it.get("price") or {}).get("value") or 0)
                    so = it.get("shippingOptions") or []
                    sh = float(so[0]["shippingCost"].get("value") or 0) if so and so[0].get("shippingCost") else 0.0
                    if p:
                        comps.append((round(p + sh, 2), t[:70]))
                        cats.append(str((it.get("leafCategoryIds") or [""])[0]))
                comps.sort()
                # 12/16 16:00（25章⑩）：Gemini の作品名（series）が同じ品の競合のどれにも無いときは、作品名の読みまちがいを疑って比べない
                # （ミクめく JK ライフの鏡音レンを「刀剣乱舞」と読んでいた）
                if KIND in ("figure", "goods") and comps and g.get("series"):
                    sw = [w_ for w_ in re.findall(r"[a-z0-9]{4,}", str(g["series"]).lower()) if w_ not in ("series", "ichiban", "kuji", "figure", "prize", "anime")]
                    if sw and not any(any(w_ in t_.lower() for w_ in sw) for _, t_ in comps):
                        comps = []
                        r["作品名の確かめ"] = "競合に「%s」が無い" % g["series"]
                w, box = size_of(c, g)
                ship = judge.ship_fedex(w, box, st_tbl)
                d = {"cost": c["price"], "dom": c.get("dom", 0), "ship": ship or 0, "fee": list_fee(), "duty": duty_rate(), "fixed": 0, "fx": cur_fx()}
                r.update(状態="新品" if cond < 3000 else "中古", 競合の数=len(comps), 競合=comps[:5],
                         カテゴリ=collections.Counter(cats).most_common(1)[0][0] if cats else "", 送料=ship)
                if MANUAL:   # 手動の品は見送りにしない：競合が無ければコストプラス、届かなければ利益の下限の値段（12/12 09:28・12/15 08:57）
                    cp_cfg = (s.get("値付けの式_第5章") or {})
                    if comps:
                        price, how, fp = judge.quote([x[0] for x in comps], d, qs)
                        if price is None and fp:
                            price, how = math.ceil(fp * 100 - 1e-6) / 100, "手動：利益の下限の値段（%s）" % how
                    else:
                        price, how, fp = judge.cost_plus(d, qs, cp_cfg)
                        how = "手動：競合なし・コストプラス（%s）" % how
                    _op = owner_usd(c)   # 12/19 20:54 オーナー「相場と会わない場合は私が金額をきめる…赤字のばあいは見送り」
                    if _op:
                        price, how = _op, "オーナーの金額 $%.2f" % _op
                    r.update(値段=price, 値段の決め方=how, フロア=fp)
                    if not ship:
                        r.update(結論="見送り", 理由="送料が出せない大きさ")
                    elif price is None:
                        r.update(結論="見送り", 理由=how)
                    else:
                        py, pr = judge.profit(price, d)
                        r.update(利益=py, 利益率=round(pr, 4), 結論="GO")
                        if _op and py < 0:
                            r.update(結論="見送り", 理由="オーナーの金額 $%.2f では赤字（%s円）" % (_op, format(int(py), ",")))
                        elif not _op and pr > float(tt.get("利益率が高すぎる線", 0.4)):   # 25章⑥（手動の品も止めて知らせる・オーナーの金額は外す）
                            r.update(結論="見送り", 理由="利益率 %.0f%% が高すぎる（読みまちがいの疑い・25章⑥）" % (pr * 100))
                        if live and r["結論"] == "GO":
                            try:
                                sku, lid, oid, title = list_manual(eb, loc, c, r, g, cond, price, fp, ship, w, box, d, r.get("カテゴリ"))
                                r.update(出品="eBay %s" % lid, SKU=sku)
                                from stock_watch import kind_of
                                rows.append({"SKU": sku, "eBayの出品ID": lid, "offerId": oid, "仕入元URL": c["url"], "仕入元の種類": kind_of(c["url"], s),
                                             "仕入値(円)": c["price"], "出品時の海外送料(円)": ship, "売値(ドル)": "%.2f" % price, "状態": "出品中",
                                             "出品日": now().strftime("%Y-%m-%d"), "タイトル": title, "eBayの状態ID": r.get("_cond", cond), "手数料率": d["fee"],
                                             "関税率": d["duty"], "固定費(円)": 0, "国内送料(円)": d["dom"], "為替": round(d["fx"], 2), "移した日時": "",
                                             "最後に値段を変えた日時": "", "メモ": "GitHubの判定と出品（手動・型番なし・%s）" % how})
                                listed.append((sku, lid, title, price))
                            except (EbayError, RuntimeError, KeyError) as e:
                                r.update(結論="エラー", 理由=(err_text(e) if isinstance(e, EbayError) else str(e))[:300])
                elif KIND == "figure" and ACC_ONLY.search(c.get("title", "")):   # 12/18：本体の無い付属品（布製の服・交換用パーツなど）は出さない（25章④）
                    r.update(結論="見送り", 理由="本体の無い付属品・交換用パーツ")
                elif len(comps) < int(tt.get("同じ品の競合の最低件数", 2)):
                    r.update(結論="見送り", 理由="同じ品の競合が%d品（%d品未満は相場が分からない）" % (len(comps), int(tt.get("同じ品の競合の最低件数", 2))))
                elif not ship:
                    r.update(結論="見送り", 理由="送料が出せない大きさ")
                else:
                    if comps:
                        price, how, fp = judge.quote([x[0] for x in comps], d, qs)
                    else:   # 12/18 21:19 オーナー「教科書の人通りやって！」：競合が無い品は教科書 第5章のコストプラス
                        price, how, fp = judge.cost_plus(d, qs, (s.get("値付けの式_第5章") or {}))
                        how = "競合なし・" + how
                        # 12/19 12:22 オーナー「1と2」：競合なしでも、見分けを少しゆるめて同じ品を探す。
                        # 同じ品の最安がフロアより安ければ出さない。フロア以上なら最安−$1 まで下げる（コストプラスのほうが安ければそのまま）
                        lm = loose_market(eb, g, me, my_ids) if price is not None else None
                        if lm:
                            r["ゆるめた同じ品"] = lm
                            if fp and lm["最安"] < fp:
                                price, how = None, "見送り：ゆるめて探した同じ品の最安 $%.2f がフロア $%.2f より安い（%s）" % (lm["最安"], fp, lm["タイトル"][:60])
                            elif price > lm["最安"] - 1:
                                price, how = round(max(fp or 0, lm["最安"] - 1), 2), how + "→ゆるめて探した同じ品の最安 $%.2f −$1" % lm["最安"]
                    if price is not None and KIND == "figure" and cond >= 3000:   # 12/17 19:48：中古は同じ品の新品の最安（送料込み）−$1 より高くしない
                        nm = new_min(eb, g, me, my_ids)
                        if nm:
                            r["新品の最安"] = nm
                            capn = round(nm - 1, 2)
                            if price > capn:
                                if fp and fp <= capn:
                                    price, how = capn, how + "→新品の最安 $%.2f −$1 まで" % nm
                                else:
                                    price, how = None, "見送り：新品の最安 $%.2f より安くできない（利益の下限 $%.2f）" % (nm, fp or 0)
                    r.update(値段=price, 値段の決め方=how, フロア=fp)
                    if price is None:
                        r.update(結論="見送り", 理由=how)
                    else:
                        py, pr = judge.profit(price, d)
                        r.update(利益=py, 利益率=round(pr, 4))
                        if pr > float(tt.get("利益率が高すぎる線", 0.4)):   # 25章⑥：利益率が高すぎる品は読みまちがいを疑って出さない（12/16 08:36）
                            r.update(結論="見送り", 理由="利益率 %.0f%% が高すぎる（競合か仕入れ先の読みまちがいの疑い・25章⑥）" % (pr * 100))
                        elif comps and c["price"] > float(qs.get("相場の中央値に対する仕入値の上限", 0.6)) * comps[len(comps) // 2][0] * d["fx"]:
                            r.update(結論="見送り", 理由="仕入値が相場の中央値の6割を超える（教科書 第21章）")
                        elif py < qs["floorYen"] or pr < qs["floorRate"] - 1e-9:
                            r.update(結論="見送り", 理由="利益の条件を満たさない")
                        elif int(tt.get("出す順位の上限", 0) or 0) and 1 + sum(1 for x in comps if x[0] < price) > int(tt.get("出す順位の上限", 0)):
                            # 12/14 19:19 オーナー「最安値から2番目まで出品して！」：同じ品の競合（外れ値も入れた全部）の中で3番目以下になる品は出さない
                            r.update(結論="見送り", 理由="%d番目の値段になる（最安か2番目だけ出す）" % (1 + sum(1 for x in comps if x[0] < price)))
                        else:
                            r.update(結論="GO")
                            app_cap = int(tt.get("出品の上限_1回", 0) or 0) if KIND == "apparel" else 0
                            shop_cap = int(tt.get("店の出品の上限_1回", 0) or 0)   # 12/17 16:46 オーナー「はい、いれて！」：楽天・Yahoo!ショッピングはカナリアから
                            if live and shop_cap and c.get("src") in ("楽天", "Yahoo!ショッピング") and shop_n[0] >= shop_cap:
                                r.update(結論="GO（後回し）", 理由="この回の楽天・Yahoo!ショッピングの出品の上限（%d品・カナリア）" % shop_cap)
                            elif live and KIND == "apparel" and app_cap and len(listed) >= app_cap:
                                r.update(結論="GO（後回し）", 理由="この回の出品の上限（%d品・カナリア）" % app_cap)
                            elif live and KIND == "figure" and tt.get("はっきりした品だけ自動", False) and not fig_clear(g, r):
                                # 12/19 18:49 オーナー「はい」（B）：見分けがまぎらわしい品（一番くじ・スケール・SPM など）は出さずに出品候補へ（オーナーが eBay で見る）
                                r.update(結論="GO", 理由="出品候補へ（見分けがまぎらわしい品はオーナーが eBay で最安値を見る）")
                            elif live and (not GOODS or KIND == "apparel"):   # グッズ・ゲーム・トレカはドライランだけ。アパレルは 12/15 19:30 オーナー「はい」で出品の道を足した
                                tj = timetable("判定と出品") or {}
                                cap, never = float(tj.get("今出す売値の上限_ドル", 0) or 0), float(tj.get("出さない売値の上限_ドル", 0) or 0)
                                key = ("app:" + re.sub(r"\W", "", str(c["id"]))[-20:]) if KIND == "apparel" else fig_key(g)
                                if key in live_keys or (KIND == "figure" and any(same_fig(g, x) for x in live_gs)):
                                    r.update(結論="見送り", 理由="同じフィギュアがもう出品中")
                                elif never and price > never:
                                    r.update(結論="見送り", 理由="売値が $%.0f を超える（出さない）" % never)
                                elif cap and price > cap:
                                    r.update(結論="GO（後回し）", 理由="高額（$%.0f 超え）は今は出さない" % cap)
                                elif listing_limit_stopped() and (listing_limit_left() or 0) < price:
                                    r.update(結論="GO（後回し）", 理由="今月の出品の上限の残りを超える")
                                else:
                                    try:
                                        if KIND == "apparel":   # 服：カテゴリは同じ品の競合でいちばん多いカテゴリ、項目は Gemini がタイトルから読んだ値（手動の型番なしと同じ道）
                                            g = dict(g, brand=g.get("maker") or "", aspects={k: v for k, v in {"Brand": g.get("maker"), "Size": g.get("size"), "Department": g.get("department"),
                                                     "Type": g.get("item_type"), "Style": g.get("item_type")}.items() if v})
                                            sku, lid, oid, title = list_manual(eb, loc, c, r, g, cond, price, fp, ship, w, box, d, r.get("カテゴリ"))
                                            cond = r.get("_cond", cond)
                                        else:
                                            sku, lid, oid, title = list_figure(eb, loc, c, r, g, cond, price, fp, ship, w, box, d)
                                            if g.get("_fb") or g.get("_gemma"):   # Gemini が戻ったら英語の名前・タイトルを直す
                                                fq = os.path.join(ROOT, "data", "フィギュア", "Geminiで直す.json")
                                                fd = load_json(fq, {}) or {}
                                                fd[sku] = {"時刻": jst(), "title": c.get("title", ""), "説明": (c.get("説明") or "")[:1500], "cond": cond, "前のタイトル": title}
                                                save_json(fq, fd)
                                        live_keys.add(key)
                                        live_gs.append(g)
                                        if listing_limit_left() is not None:
                                            listing_limit_spend(price)
                                        r.update(出品="eBay %s" % lid, SKU=sku)
                                        from stock_watch import kind_of
                                        rows.append({"SKU": sku, "eBayの出品ID": lid, "offerId": oid, "仕入元URL": c["url"], "仕入元の種類": kind_of(c["url"], s),
                                                     "仕入値(円)": c["price"], "出品時の海外送料(円)": ship, "売値(ドル)": "%.2f" % price, "状態": "出品中",
                                                     "出品日": now().strftime("%Y-%m-%d"), "タイトル": title, "eBayの状態ID": cond, "手数料率": d["fee"],
                                                     "関税率": d["duty"], "固定費(円)": 0, "国内送料(円)": d["dom"], "為替": round(d["fx"], 2), "移した日時": "",
                                                     "最後に値段を変えた日時": "", "メモ": "GitHubの判定と出品（%s・%s）FIG:%s" % (NAME, how, key)})
                                        listed.append((sku, lid, title, price))
                                        if c.get("src") in ("楽天", "Yahoo!ショッピング"):
                                            shop_n[0] += 1
                                    except (EbayError, RuntimeError, KeyError) as e:
                                        r.update(結論="エラー", 理由=(err_text(e) if isinstance(e, EbayError) else str(e))[:300])
            res.append(r)
            if r.get("出品") or ((r["結論"] in ("見送り",) or (MANUAL and r["結論"] == "エラー")) and not (g or {}).get("_fb")):
                done[c["id"]] = {"t": time.time(), "結論": r["結論"]}
        time.sleep(1)
    if rows:
        save_ledger(rows, list(rows[0].keys()), "フィギュアの判定")
    old = load_json(OUTP, {}).get("結果", [])
    keep = {x["id"]: x for x in old}
    keep.update({x["id"]: dict(x, 時刻=jst()) for x in res})
    save_json(OUTP, {"時刻": jst(), "本番": bool(cfg.get("本番")), "モデル": model, "結果": list(keep.values())[-500:]})
    if KIND == "figure" and not TRY:   # 12/17 19:32：出したフィギュアの英語の見分け（毎日の値段の見直し fig_reprice が同じ見分けで競合を読む）
        fp_ = os.path.join(ROOT, "data", "フィギュア", "出品の英語.json")
        mm = load_json(fp_, {}) or {}
        for x in res:
            if x.get("SKU") and x["SKU"] not in mm:
                mm[x["SKU"]] = {"商品名": x["商品名"], "英語": x.get("英語") or {}, "状態": x.get("状態"), "url": x.get("url")}
        save_json(fp_, mm)
    try:   # 12/18 オーナー：出品したときの利益・利益率・発送・どのあたりに出したかを在庫の欄に
        import listing_note
        if not TRY:
            listing_note.record(res)
    except Exception as e:
        print("出品時の記録:", e)
    save_json(os.path.join(D, "判定済み.json"), {k: v for k, v in done.items() if time.time() - v["t"] < 14 * 86400})
    # 12/15 19:20 オーナー「はい」：検索語ごとの成績（判定・GO・出品・見送りの理由）。1週間ごとに入れかえるのに使う。
    try:
        sp = os.path.join(D, "検索語の成績.json")
        st = load_json(sp, {"始めた": jst(), "語": {}})
        for x in res:
            w = x.get("検索語") or "（不明）"
            if x["結論"] in ("あとで", "エラー"):
                continue
            e = st["語"].setdefault(w, {"判定": 0, "GO": 0, "出品": 0, "見送り": 0, "理由": {}, "最後": ""})
            seen = e.setdefault("見た品", [])
            if x["id"] in seen and not x.get("SKU"):
                continue   # 同じ品を何回判定しても1回と数える（ドライランの GO は毎回判定し直すので、数が増えすぎていた）
            if x["id"] not in seen:
                seen.append(x["id"]); e["見た品"] = seen[-500:]
            e["判定"] += 1
            if str(x["結論"]).startswith("GO"):
                e["GO"] += 1
                if x.get("SKU"):
                    e["出品"] += 1
            else:
                e["見送り"] += 1
                k = re.sub(r"[0-9$.,]+", "#", str(x.get("理由") or ""))[:30]
                e["理由"][k] = e["理由"].get(k, 0) + 1
            e["最後"] = jst()
        st["時刻"] = jst()
        save_json(sp, st)
    except Exception as ex:
        print("検索語の成績を書けなかった：", ex)
    cnt = collections.Counter(x["結論"] for x in res)
    gos = [x for x in res if x["結論"] == "GO"]
    msg = "【" + NAME + "の判定%s】%s 判定 %d品：%s" % ("・出品" if live else "・ドライラン", jst(), len(res), "・".join("%s %d" % kv for kv in cnt.most_common()))
    for x in gos[:10]:
        msg += "\n✓ %s｜仕入 %d円 → $%.2f（利益 %d円・競合 %d品）%s" % ((x["英語"].get("name_en") or x["商品名"])[:60], x["仕入値"], x["値段"], x["利益"], x["競合の数"], x["url"])
    for sku, lid, title, price in listed:
        msg += "\n🟢 出品 %s $%.2f %s https://www.ebay.com/itm/%s" % (sku, price, title, lid)
    notify(msg)
    print(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
