"""為替を毎日読む（12/13 15:58 オーナー「全て取り入れて」・zaiko の指示書）。
- 朝と夕方（日本時間 6:13・18:13）に、本当の為替（ドル円）を公開の API から読む（frankfurter.app＝欧州中央銀行の値、読めなければ open.er-api.com）。
- 使う値 = min(今の値, 直近7回の最小) × (1 − 店の設定 値付けの式_第5章 → 為替_円高側の余裕（0.03）)。読めなければ前の値のまま（無ければ 為替_読めないとき 150）。
- data/為替.json に書くだけ。値付けに使うのは 店の設定 → 為替は毎日読んだ値 が true のとき（common.cur_fx）。"""
import json, os, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, jst, load_json, save_json, settings, write_run, mark_started

NAME = "為替"
P = os.path.join(ROOT, "data", "為替.json")


def read_rate():
    for url, pick in (("https://api.frankfurter.app/latest?from=USD&to=JPY", lambda d: d["rates"]["JPY"]),
                      ("https://open.er-api.com/v6/latest/USD", lambda d: d["rates"]["JPY"])):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ihdj81-fx"}), timeout=20) as r:
                return float(pick(json.loads(r.read().decode()))), url.split("/")[2]
        except Exception as e:
            print("読めない", url, str(e)[:120])
    return None, None


def main():
    mark_started(NAME)
    f = settings().get("値付けの式_第5章", {})
    d = load_json(P, {"記録": []})
    v, src = read_rate()
    if v:
        d["記録"] = (d.get("記録", []) + [{"時刻": jst(), "値": round(v, 3), "出どころ": src}])[-14:]
    vals = [x["値"] for x in d.get("記録", [])][-7:]
    if vals:
        use = round(min(vals) * (1 - float(f.get("為替_円高側の余裕", 0.03))), 2)
        d.update(今の値=vals[-1], 使う値=use, 時刻=jst())
    elif not d.get("使う値"):
        d["使う値"] = f.get("為替_読めないとき", 150)
    d["_説明"] = __doc__.strip().splitlines()[0]
    save_json(P, d)
    print("今の値", d.get("今の値"), "使う値", d.get("使う値"), "値付けに使う" if f.get("為替は毎日読んだ値") else "（まだ値付けには使っていない）")
    write_run(NAME, bool(v), 1 if v else 0, 0 if v else 1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
