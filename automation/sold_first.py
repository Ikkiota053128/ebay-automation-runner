"""売れた型番を先に探す。12/04 21:23 オーナー「明日これを中心に自動リサーチして！型番も追加して！これは直近30日に売れた商品！」
- data/型番リスト/売れた型番.json：{"期限": "YYYY-MM-DD HH:MM JST", "型番": [{"maker", "model", ...}]}
- 期限までは、店の地引網・メルカリ・ラクマの地引網が毎回この型番を先頭で探す（期限のあとも型番リストには残る）。
- 判定と出品も、この型番の品をいちばん先に判定する。"""
import os, re, datetime
from common import ROOT, load_json

P = os.path.join(ROOT, "data", "型番リスト", "売れた型番.json")


def _key(s):
    return re.sub(r"[^0-9A-Z]", "", str(s or "").upper())


def sold_rows():
    d = load_json(P, {})
    try:
        lim = datetime.datetime.strptime(d.get("期限", "")[:16], "%Y-%m-%d %H:%M")
        now = datetime.datetime.utcnow() + datetime.timedelta(hours=9)
        if now > lim:
            return []
    except Exception:
        return []
    return [r for r in d.get("型番", []) if r.get("model")]


def sold_keys():
    return {_key(r["model"]) for r in sold_rows()}


def put_first(todo, compile_fn, skip=lambda m: False):
    """todo（型番の dict の並び）の先頭に、売れた型番を入れる（もうある型番は前に動かす）。"""
    rows = sold_rows()
    if not rows:
        return todo, 0
    ks = {_key(r["model"]) for r in rows}
    first = [m for m in compile_fn([{"maker": r.get("maker", ""), "model": r["model"]} for r in rows]) if not skip(m)]
    rest = [m for m in todo if _key(m.get("model")) not in ks]
    return first + rest, len(first)
