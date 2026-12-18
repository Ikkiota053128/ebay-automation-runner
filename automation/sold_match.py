"""出品の前の確かめ：仕入れ先の商品名が、Terapeak の売れた言葉と同じ品か（12/18 22:49 オーナー「出品はちゃんと売れてる型番、商品名から出てることをちゃんと確認してから、出品して！」）
売れた言葉の大事な言葉（作品・キャラクター・番号・賞・シリーズ）が全部、仕入れ先の商品名にある品だけ「同じ品」とする。
メーカー名・一番くじ・フィギュアなどの広い言葉は、無くてもよい。略し方のちがい（ヒロアカ＝僕のヒーローアカデミア など）は同じとみなす。"""
import re, unicodedata

OPTIONAL = {"フィギュア", "figure", "一番くじ", "くじ", "海洋堂", "メディコス", "アルター", "グッスマ", "グッドスマイル", "フリュー", "セガ", "sega",
            "バンダイ", "bandai", "メガハウス", "初回限定", "限定", "新品", "未開封", "プレミアム", "プレミアムフィギュア", "フィギュア新品"}
SYN = {
    "ヒロアカ": ["僕のヒーローアカデミア", "ヒーローアカデミア", "myheroacademia"],
    "まどマギ": ["まどか☆マギカ", "まどかマギカ", "まどか★マギカ", "madokamagica", "魔法少女まどか"],
    "モンハン": ["モンスターハンター", "monsterhunter"],
    "ジョジョ": ["jojo", "ジョジョの奇妙な冒険"],
    "キングダムハーツ": ["kingdomhearts"],
    "コードギアス": ["codegeass"],
    "ワンピース": ["onepiece"],
    "ドラゴンボール": ["dragonball"],
    "鬼滅の刃": ["鬼滅", "demonslayer"],
    "呪術廻戦": ["呪術"],
    "ペルソナ5": ["persona5", "ペルソナ５"],
    "ウマ娘": ["umamusume"],
    "ガンダム": ["gundam"],
    "ブルーロック": ["bluelock"],
    "らき☆すた": ["らきすた", "らき★すた"],
    "エルバフ": ["elbaf", "giantbash"],
    "ラストワン": ["ラストワン賞", "lastone"],
    "紅き仮面のサイヤ人": ["赤き仮面のサイヤ人"],
    "superheroes": ["スーパーヒーロー", "ドラゴンボール超"],
    "s.h.figuarts": ["フィギュアーツ", "shfiguarts"],
    "s.h.monsterarts": ["モンスターアーツ", "shmonsterarts"],
    "figma": ["フィグマ"],
    "ねんどろいど": ["nendoroid"],
}


def nz(s):
    s = unicodedata.normalize("NFKC", s or "").lower()
    return re.sub(r"[\s・･\-－‐_.,，、!！?？/／()（）「」『』【】\[\]〈〉<>＜＞\"'“”~〜]", "", s)


def _has(tok, t):
    """(あるか, 使った文字を消した商品名)。作品名の略し方で合ったときは、その文字を消す（「まどか☆マギカ」の中の「まどか」をキャラクター名と数えない）"""
    k = nz(tok)
    if not k:
        return True, t
    for key, alts in SYN.items():
        if nz(key) == k:
            for a in [key] + alts:
                if nz(a) in t:
                    return True, t.replace(nz(a), " ", 1)
    if k in t:
        return True, t.replace(k, " ", 1)
    return False, t


def missing(word, title):
    """売れた言葉のうち、仕入れ先の商品名に無い大事な言葉（空なら同じ品）"""
    t = nz(title)
    out = []
    toks = [x for x in (word or "").split() if nz(x) not in {nz(o) for o in OPTIONAL}]
    toks.sort(key=lambda x: 0 if any(nz(k) == nz(x) for k in SYN) else 1)   # 作品名を先に消してからキャラクター名を見る
    for tok in toks:
        h, t = _has(tok, t)
        if not h:
            out.append(tok)
    return out


def ok(word, title):
    return bool(word) and not missing(word, title)
