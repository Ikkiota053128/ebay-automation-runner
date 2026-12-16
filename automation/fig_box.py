"""フィギュアの箱の大きさを仕入れ先の説明から読む（12/16 11:00 オーナー「はい」：ネットから箱の長さなどを取る）
1) 説明に箱の大きさ（25×15×12cm など）があればそれ
2) 無ければ全高（サイズ：約25cm・全高約18cm・高さ約20cm）から箱を出す：長い辺＝全高＋5cm・横＝その62%・奥＝その50%
3) どれも読めなければ None（今までの3つの大きさのまま）
"""
import re

NUM = r"(\d{1,2}(?:\.\d)?)"
BOX = re.compile(r"(?:箱|外箱|パッケージ|梱包)[^\n。]{0,12}?" + NUM + r"\s*(?:cm)?\s*[x×*＊ｘ]\s*" + NUM + r"\s*(?:cm)?\s*[x×*＊ｘ]\s*" + NUM + r"\s*cm", re.I)
HT = re.compile(r"(?:全高|高さ|サイズ|大きさ|全長|H)\s*[:：】]?\s*(?:約|およそ|全高)?\s*" + NUM + r"\s*(?:cm|ｃｍ|センチ)", re.I)
MM = re.compile(r"(?:全高|高さ)\s*[:：】]?\s*(?:約)?\s*(\d{2,3})\s*mm", re.I)


def read_box(text):
    """戻り値 (重さg, "LxWxH", 根拠) か None"""
    s = str(text or "")
    m = BOX.search(s)
    if m:
        a = sorted([float(x) for x in m.groups()], reverse=True)
        if 8 <= a[0] <= 60 and a[2] >= 3:
            l, w, h = [int(round(x)) + 2 for x in a]          # 梱包の分 各辺＋2cm
            return _wt(a[0]), "%dx%dx%d" % (l, w, h), "箱 %s" % m.group(0)[:30]
    hs = [float(x) for x in HT.findall(s)] + [float(x) / 10 for x in MM.findall(s)]
    hs = [x for x in hs if 8 <= x <= 45]
    if hs:
        H = max(hs)
        L = H + 5
        a = sorted([round(L), max(14, round(L * 0.62)), max(10, round(L * 0.5))], reverse=True)
        return _wt(H), "%dx%dx%d" % tuple(a), "全高 約%gcm" % H
    return None


def _wt(h):
    return 400 if h <= 15 else 700 if h <= 22 else 900 if h <= 30 else 1500
