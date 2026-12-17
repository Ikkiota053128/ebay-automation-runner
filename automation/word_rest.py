"""反応が悪い言葉を休ませる（12/17 13:53 オーナー「無限にして、型番そだてるようにして！出品して、ダメな型番はやすませるようにして！」）。

オーナーが送った売れた品の言葉（data/<種類>/売れた検索語.json）は数の上限なしで入れ、出品の結果で育てる（26章・言葉は推測で足さない）。
言葉ごとに、その言葉で見つけた品（検索語の成績.json の「見た品」）から出した品を台帳の仕入元URLで引き、
- A：2品以上出して、どれも反応なし（出品から14日以上で直近30日の閲覧0回・ウォッチ0、または出品から60日を超えて売れていない）→ 90日休ませる
- B：出品できる品が出ない（GO が0のまま、前に戻してから30回以上判定）→ 14日休ませる（探す枠を売れる言葉に回す）
一度でも売れた品のある言葉は休ませない。休みが明けたら自動で戻す（もう一度試す）。
休ませた言葉は地引網が探さず、判定もしない（data/<種類>/休ませる言葉.json）。
"""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from common import ROOT, load_json, save_json, now, read_ledger, notify  # noqa: E402

KINDS = ["フィギュア", "アニメグッズ", "ゲーム", "おもちゃと本"]
A_DAYS, B_DAYS, B_JUDGE, MIN_LIST, AGE, UNSOLD = 90, 14, 30, 2, 14, 60


def main():
    t = now()
    today = t.date()
    stamp = t.strftime("%Y-%m-%d %H:%M")
    led = read_ledger()
    views = (load_json(os.path.join(ROOT, "data", "判定", "閲覧数_30日.json"), {}) or {}).get("数", {}) or {}
    wat = load_json(os.path.join(ROOT, "data", "判定", "ウォッチ数.json"), {}) or {}
    wat = wat.get("数", wat) if isinstance(wat, dict) else {}
    rep = []
    for kind in KINDS:
        D = os.path.join(ROOT, "data", kind)
        words = (load_json(os.path.join(D, "売れた検索語.json"), {}) or {}).get("語") or []
        # 12/17 17:45 オーナー「教科書通に戻して」：ふだんの検索語も同じく結果で育てる（休ませる・戻す）
        _bw = load_json(os.path.join(D, "検索語.json"), []) or []
        _bw = _bw.get("語", []) if isinstance(_bw, dict) else _bw
        words = list(words) + [w for w in _bw if w not in words]
        stats = load_json(os.path.join(D, "検索語の成績.json"), {}) or {}
        stats = stats.get("語", stats)
        rp = os.path.join(D, "休ませる言葉.json")
        rs = load_json(rp, {}) or {}
        rest, back = rs.get("休み", {}), rs.get("戻した", {})
        # 休みが明けた言葉を戻す
        for w in list(rest):
            if rest[w].get("まで", "") <= stamp:
                back[w] = {"日時": stamp, "判定": (stats.get(w) or {}).get("判定", 0)}
                rep.append(f"{kind} 戻した：{w}")
                del rest[w]
        for w in words:
            if w in rest:
                continue
            s = stats.get(w) or {}
            ids = [str(x).split(":", 1)[-1] for x in (s.get("見た品") or []) if x]
            rows = [r for r in led if any(i and i in (r.get("仕入元URL") or "") for i in ids)]
            if any(r.get("状態") == "売れた" for r in rows):
                continue
            bad = 0
            for r in rows:
                try:
                    age = (today - dt.date.fromisoformat((r.get("出品日") or "")[:10])).days
                except Exception:
                    continue
                lid = r.get("eBayの出品ID") or ""
                v, wc = int(views.get(lid, 0) or 0), int((wat.get(lid) or wat.get(r["SKU"]) or 0) if isinstance(wat, dict) else 0)
                if (age >= AGE and v == 0 and wc == 0) or (r.get("状態") == "出品中" and age > UNSOLD):
                    bad += 1
            listed = len([r for r in rows if r.get("出品日")])
            if listed >= MIN_LIST and bad == listed:
                rest[w] = {"から": stamp, "まで": (t + dt.timedelta(days=A_DAYS)).strftime("%Y-%m-%d %H:%M"), "理由": f"A：{listed}品出してどれも反応なし"}
            elif s.get("GO", 0) == 0 and listed == 0 and s.get("判定", 0) - (back.get(w) or {}).get("判定", 0) >= B_JUDGE:
                rest[w] = {"から": stamp, "まで": (t + dt.timedelta(days=B_DAYS)).strftime("%Y-%m-%d %H:%M"), "理由": f"B：{s.get('判定')}回判定して GO 0"}
            else:
                continue
            rep.append(f"{kind} 休ませる：{w}（{rest[w]['理由']}）")
        rs.update({"時刻": jst(t), "休み": rest, "戻した": back})
        save_json(rp, rs)
        print(f"{kind}：言葉 {len(words)}・休み {len(rest)}・探す {len([w for w in words if w not in rest])}")
    print("\n".join(rep) or "変わりなし")
    if rep:
        notify("🌱 言葉を育てる（毎日）\n" + "\n".join(rep[:40]))
    return 0


def jst(t):
    return t.strftime("%Y-%m-%d %H:%M JST")


if __name__ == "__main__":
    sys.exit(main())
