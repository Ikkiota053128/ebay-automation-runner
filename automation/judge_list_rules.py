"""判定と出品（judge_list）の見送りの決まりの言葉。一括の出品（bulk_list）でも同じものを使う（12/03 17:38）。judge_list.py と同じ中身。"""
import re
BIKE = re.compile(r"自転車|ロードバイク|クロスバイク|MTB|マウンテンバイク|カセットスプロケット|スプロケット|ディレイラー|ディレーラー|クランク|チェーンリング|ブレーキ|シフター|STIレバー|ハブ|ホイール|ボトムブラケット|ペダル|デュラエース|DURA-?ACE|アルテグラ|ULTEGRA|ティアグラ|TIAGRA|クラリス|CLARIS|DEORE|デオーレ", re.I)
BIKE_MODEL = re.compile(r"(BR|RD|FD|ST|FC|CS|WH|SL|PD|BL|SM|HB|FH|CN|BB|SG|MT)-?[A-Z]{0,2}\d", re.I)
HEAVY = re.compile(r"カーオーディオ|カーナビ|カーステ|カーアンプ|パワーアンプ|プリメイン|アンプ|スピーカー|サブウーファー|ウーファー|ウーハー|レコードプレーヤー|ターンテーブル|"
                   r"カセットデッキ|デッキ|コンポ|レシーバー|チューナー|CDプレーヤー|CDプレイヤー|DVDプレーヤー|ブルーレイ|シンセサイザー|キーボード|電子ピアノ|ミキサー|"
                   r"1DIN|2DIN|１DIN|２DIN|car audio|amplifier|subwoofer|speakers?\b|turntable|receiver|cassette deck|synthesizer|keyboard", re.I)
# 12/05 06:04 オーナー「出品しないで！」（Panasonic RX-MDX77 CD/MD ラジカセ）：ラジカセ類は「ポータブル」と書いてあっても大きい品
BIG_ALWAYS = re.compile(r"ラジカセ|CDラジカセ|MDラジカセ|ラジオカセット|CDラジオ|MDラジオ|パーソナルMDシステム|パーソナルシステム|ミニコンポ|"
                        r"boom ?box|radio cassette|cd radio|md radio|personal md system|RX-[A-Z]{1,3}\d|RC-[A-Z]{1,3}\d|CFD-|ZS-[A-Z]?\d|RX-MD|RX-ED|RX-DT|RX-FT|RX-MDX", re.I)
LIGHT = re.compile(r"ポータブル|ウォークマン|walkman|portable|ヘッドホンアンプ|ポタアン|イヤホン|ヘッドホン|ミニキーボード|volca|リズムマシン|エフェクター|ペダル|"
                   r"ワイヤレススピーカー|bluetoothスピーカー|ポケット|小型|カメラ|レンズ|時計", re.I)


# 12/08 04:21 オーナー「今後こういった商品は出さないようにして！できるだけ返品されづらく、売れやすい商品を商品して！」：
# 仕入れ先の商品名・説明に、ジャンク・動作未確認・本体の働きに関わる不具合が書いてある品は出さない
JUNK = [
    (r"ジャンク|部品取り|現状品|訳あり|難あり", "ジャンク・部品取り・現状品"),
    (r"動作未確認|動作確認(は)?(して|出来|でき)(い)?(ません|ない|ず)|動作確認できていない|通電未確認|電源未(チェック|確認)|未チェック", "動作未確認"),
    (r"電源[^。\n]{0,6}(入りません|入らない|入らず|つかない|つかず|付かない)|通電不良|起動(しない|しません|不良)", "電源が入らない"),
    (r"(動作不良|作動不良|不動|動作しません|動作しない|動きません)", "動作しない"),
    (r"(エラー|ERROR)[^。\n]{0,10}(出|表示|発生)", "エラーが出る"),
    (r"(映り込み|映りこみ|写り込み)", "写真に影・カビが写る"),
    (r"ボタン[^。\n]{0,10}(反応(いたし|し)?ません|反応しない|効かない|利かない)", "ボタンが効かない"),
    (r"(液晶|画面|モニター|ファインダー)[^。\n]{0,10}(縦線|横線|表示不良|映らない|表示されない|映りません|表示しません)", "画面・ファインダーの不良"),
    (r"(ピント|フォーカス|ズーム|シャッター)[^。\n]{0,8}(合わない|合いません|不良|動かない|切れない|切れません)", "ピント・ズーム・シャッターの不良"),
    (r"異音", "異音"),
    (r"(レンズ)[^。\n]{0,8}(カビ|クモリ|曇り)[^。\n]{0,6}(あり|有り|発生|見られ|がございます)", "レンズのカビ・クモリ"),
    (r"全体的に状態が悪い", "全体的に状態が悪い"),
]
_POLICY = re.compile(r"扱いとなります|お求めの方|購入しないで|ご遠慮|保証や初期不良|限定一品|お見逃し|競争は必至|予備モジュール|"
                     r"場合が(?:あり|ござい)ます|場合もございます|ご了承|あらかじめ|予め|ご理解|ご容赦|神経質な方|ノークレーム|返品|当店|ストア|店舗")
_NEGJ = re.compile(r"(なし|ありません|ございません|無し|ない|問題なく|問題ありません|良好|正常)")


def junk_reason(*texts):
    """出してはいけない（返品されやすい）品なら理由を返す。無ければ ""。注意書き・宣伝の文と打ち消しは数えない"""
    t = "\n".join(str(x or "") for x in texts)
    t = "\n".join(x for x in re.split(r"[。\n！!？?]", t) if x.strip() and not _POLICY.search(x))
    for rx, why in JUNK:
        for m in re.finditer(rx, t):
            if _NEGJ.search(t[m.end():m.end() + 6]) and why not in ("ジャンク・部品取り・現状品", "動作未確認"):
                continue
            return why
    return ""


# 12/08 04:22 オーナー「状態も合わせて」：中古の状態を仕入れ先の表示に合わせる（いつも Used - Excellent にしない・実物より良く書かない）
GRADE = [  # (日本語, ConditionID)。上から見て、最初に当たったもの
    (r"全体的に状態が悪い|[CＣ]ランク|ランク[：:\s]*[CＣ]\b|並品|難あり|使用感(が)?(強|多|目立)", 5000),
    (r"(?<!やや)傷や汚れあり|(?<!やや)キズや汚れあり|[BＢ]ランク|ランク[：:\s]*[BＢ](?![+＋])|使用感(が)?あり|使用感があります", 5000),
    (r"やや傷や汚れあり|やや傷|小傷|スレ傷|擦れ傷|[BＢ][+＋]ランク|ランク[：:\s]*[BＢ][+＋]|良品", 4000),
    (r"目立った傷や汚れなし|未使用に近い|新品同様|[SＳAＡ]ランク|ランク[：:\s]*[SＳAＡ]|美品|極美品", 3000),
]
COND_NAME = {3000: "USED_EXCELLENT", 4000: "USED_VERY_GOOD", 5000: "USED_GOOD", 6000: "USED_ACCEPTABLE"}


def cond_grade(*texts):
    """仕入れ先の状態の表示から中古の ConditionID（3000/4000/5000）。分からなければ None。注意書きの文は数えない"""
    t = "\n".join(str(x or "") for x in texts)
    t = "\n".join(x for x in re.split(r"[。\n！!？?]", t) if x.strip() and not _POLICY.search(x))
    for rx, cid in GRADE:
        if re.search(rx, t):
            return cid
    return None


_ALLOWED = {}


def allowed_conds(eb, cat):
    """カテゴリで使える ConditionID の一覧（Metadata API・覚えておく）。読めなければ None"""
    cat = str(cat or "")
    if cat in _ALLOWED:
        return _ALLOWED[cat]
    try:
        _, j = eb.call("GET", "/sell/metadata/v1/marketplace/EBAY_US/get_item_condition_policies?filter=categoryIds:%7B" + cat + "%7D")
        ids = set()
        for p in (j or {}).get("itemConditionPolicies") or []:
            for c in p.get("itemConditions") or []:
                try:
                    ids.add(int(c.get("conditionId")))
                except Exception:
                    pass
        _ALLOWED[cat] = ids or None
    except Exception:
        _ALLOWED[cat] = None
    return _ALLOWED[cat]


def fit_cond(want, allowed):
    """使えない状態なら、それより悪い側でいちばん近い状態に（無ければ 3000 のまま）"""
    if not allowed or want in allowed:
        return want
    worse = sorted(x for x in allowed if x >= want and x < 7000)
    return worse[0] if worse else (3000 if 3000 in allowed else want)


# 12/19 07:07 オーナー「C：「〜様」「専用」の出品を候補から外す。」（オーナーに変えると言われた）
# フリマの「○○様専用」「お取り置き」の出品は、ほかの人が買えない（仕入れられない）ので候補にしない。
# 「シャア専用ザク」「かぐや様は告らせたい」「王様ランキング」「仕様」などは外さない。
_RSV_TITLE = re.compile(
    r"^\s*[【\[（(]?\s*\S{1,15}?(?<![仕模同王神殿皆客奥])(?:様|さま)\s*(?:専用|用)?\s*[】\]）)]?(?:\s|$|・|/|／)"   # 頭に「s*9様 」「○○さま専用 」（仕様・王様・神様などは外さない）
    r"|(?:様|さま|さん|ちゃん)\s*専用|専用\s*(?:出品|ページ|商品|です|になります)|"
    r"お取り?置き(?:中|品|商品|です)?(?!不可|できません|は?お?断り)|取置(?:中|き中)|購入不可|購入しないで|ご購入はご遠慮", re.I)
_RSV_DESC = re.compile(r"(?:様|さま|さん)\s*専用|専用\s*(?:出品|ページ)です|お取り?置き(?:中|品|商品)です", re.I)


def reserved(title, desc=""):
    """フリマの「〜様専用」「お取り置き」の出品か。当たったら、当たった文字を返す（無ければ None）。"""
    m = _RSV_TITLE.search(title or "")
    if m:
        return m.group(0).strip()
    m = _RSV_DESC.search(desc or "")
    return m.group(0).strip() if m else None
