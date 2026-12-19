"""12/19 07:17 オーナー「はい、お願いします。From Japanじゃなくて、Japanだけ入れて！」：
出品中の品のタイトルを、ほかのセラーの形（メーカー → シリーズ → 作品 → くじの名前 → 賞 → キャラクター → ライン → Figure → 状態 → Japan）に並べ直す案（読むだけ）。
今のタイトルの言葉は消さない（Used・From・くり返しだけ外す）。足すのは 出品の英語.json（仕入れ先の商品名から読んだ値）と fig_spec（仕入れ先の商品名の状態・メーカー）だけ。"""
import csv, json, re, sys
sys.path.insert(0, __import__("os").path.dirname(__file__))
import title_make, fig_spec
from common import ROOT as D
COND = r"Tested Working|Unopened|Sealed|Opened|Displayed|Loose|w/ Box|Complete|New"
KUJI = r"Amusement Ichiban Kuji|Ichiban Kuji(?: Premium)?|Happy Kuji|Furyu Kuji|Sega Lucky Kuji|Lucky Kuji"
FRONT = r"(?:Figuarts ZERO|S\.H\.Figuarts|S\.H\.MonsterArts|Nendoroid|figma|POP UP PARADE(?: L)?|Revoltech|Chogokin Tamashii|Chogokin|Super Action Statue|Chozo Kado|METAL ROBOT Spirits|ROBOT Spirits|Look Up|Q ?posket|G\.E\.M\.?(?: Series)?|P\.O\.P|Portrait\.?\s?Of\.?\s?Pirates|Saint Cloth Myth EX|Myth Cloth EX|Myth Cloth|ARTFX J|MAFEX|BUZZmod|Luminasta|Premium Figure)(?:\s+(?:No\.\s?)?\d{2,4}(?:-DX)?\b)?"
BACK = r"MASTERLISE(?: EXPIECE)?|SMSP|SPM"

def take(t, pat):
    m = re.search(r"(?i)(?<![\w-])(" + pat + r")(?![\w-])", t)
    if not m:
        return t, ""
    return (t[:m.start()] + " " + t[m.end():]), m.group(1)

def shape(cur, e=None, jp="", style="maker"):
    """並べ直したタイトルと、メモ（並べ直さなかったときの理由）を返す。e=英語の見分け（Gemini）・jp=仕入れ先の商品名"""
    cur = (cur or "").strip()
    e = e or {}
    t = re.sub(r"(?i)\s+(from\s+)?japan$", "", cur)
    t = re.sub(r"(?<![\w-])Used(?![\w-])", " ", t)
    sp = fig_spec.spec(title_make.clean_src(jp)) if jp else {"cond": [], "maker": ""}
    parts = {}
    # 状態の言葉（今のタイトルにある言葉＋仕入れ先の商品名から読めた言葉）
    conds = []
    while True:
        t, c = take(t, COND)
        if not c: break
        if c.lower() not in [z.lower() for z in conds]: conds.append(c)
    for c in sp.get("cond") or []:
        if c.lower() not in [z.lower() for z in conds] and not (c == "Sealed" and "Unopened" in conds):
            conds.append(c)
    order = ["Tested Working", "New", "Sealed", "Unopened", "Opened", "Displayed", "Loose", "Complete", "w/ Box"]
    conds.sort(key=lambda c: next((i for i, o in enumerate(order) if o.lower() == c.lower()), 99))
    t, fig = take(t, r"Figure")
    # メーカー
    maker = ""
    for mk in [e.get("maker") or "", sp.get("maker") or ""]:
        if not mk: continue
        t2, got = take(t, re.escape(mk))
        if got: t, maker = t2, got; break
    if not maker:
        for mk in ["Bandai Spirits", "Banpresto", "Bandai", "SEGA", "FuRyu", "Good Smile Company", "Good Smile", "Max Factory", "Kotobukiya", "MegaHouse", "Medicos", "Kaiyodo", "Alter", "Taito", "Takara Tomy"]:
            t2, got = take(t, re.escape(mk))
            if got: t, maker = t2, got; break
    if not maker:
        # 仕入れ先の商品名に書いてあるメーカー、無ければ eBay の項目 Brand に入れるメーカー（決まったメーカーの名前だけ・21章の「項目の値」）
        known = ["Bandai Spirits", "Banpresto", "Bandai", "SEGA", "FuRyu", "Good Smile Company", "Max Factory", "Kotobukiya", "MegaHouse",
                 "Medicos", "Kaiyodo", "Alter", "Taito", "Takara Tomy", "Aniplex", "FREEing", "Union Creative", "Square Enix", "Hasbro"]
        em = e.get("maker") or ""
        maker = (sp.get("maker") or "") or next((k for k in known if k.lower() == em.lower()), "")
    t, kuji = take(t, KUJI)
    t, front = take(t, FRONT)
    t, back = take(t, BACK)
    series = e.get("series") or ""
    pz = cha = kti = ser = ""
    ms = re.search(r"(?i)(?<![\w-])" + re.escape(series) + r"(?![\w-])", t) if series else None
    if ms:   # 作品名が読めた品だけ、賞・キャラクターを並べ直す（読めない品は今の並びのまま）
        # 作品のかたまり＝作品名から、賞かキャラクターの手前まで（Splatoon 3 Part 2・Code Geass … R2 などを切らない）
        prize0 = (e.get("prize") or "").strip()
        ends = []
        for pat in [r"Last One(?: Prize)?"] + ([r"(?:Prize\s+%s|%s\s+Prize|%s)(?![\w-])" % ((re.escape(prize0),) * 3)] if prize0 and len(prize0) <= 3 else []) + ([re.escape(e.get("character"))] if e.get("character") else []):
            m2 = re.search(r"(?i)(?<![\w-])" + pat, t[ms.end():])
            if m2: ends.append(ms.end() + m2.start())
        end = min(ends) if ends else ms.end()
        ser = t[ms.start():end].strip()
        t = t[:ms.start()] + " " + t[end:]
        prize = (e.get("prize") or "").strip()
        t2, lo = take(t, r"Last One(?: Prize)?")
        if lo: t, pz = t2, "Last One Prize"
        elif prize and len(prize) <= 3:
            t2, g = take(t, r"(?:Prize\s+%s|%s\s+Prize|%s)" % ((re.escape(prize),) * 3))
            if g: t, pz = t2, prize.upper() + " Prize"
        ch = e.get("character") or ""
        if ch:
            t, cha = take(t, re.escape(ch))
    rest = re.sub(r"\s+", " ", t).strip(" -,/")
    mk_w = maker if maker and not re.search(re.escape(maker), kuji + front, re.I) else ""
    if style == "chara":   # 12/19 15:12 オーナー「試して！」：売れた品の形（作品 → キャラクター → 賞 → ライン → くじ → メーカー）。80文字を超えたらメーカー、次にくじの言葉を外す
        if not (ser and cha):
            return title_make.no_waste(cur), {"作品かキャラが読めないので並べ直さない": True}
        head = [w for w in [ser, kti, cha] if w] + ([rest] if rest else []) + [w for w in [pz, front, kuji, mk_w] if w]
        rest = ""   # 残りの言葉（Super Saiyan 4・Kid など）はキャラクターのすぐあと
    else:
        head = [w for w in [mk_w, kuji, front, ser, kti, pz, cha] if w]
    body = " ".join(head + ([rest] if rest else []) + ([back] if back else []))
    if any(c.lower() in ("unopened", "sealed") for c in conds):
        conds = [c for c in conds if c.lower() not in ("opened", "displayed", "loose")]
    tailw = (["Figure"] if (fig or re.search(r"(?i)figure|statue", cur)) and not re.search(r"(?i)\b(figure|statue)\b", body) else []) + conds
    # 80文字まで、仕入れ先の商品名から読めた本当の言葉（スケール・材質・大きさ・年）を Figure の前に足す
    for k in ["scale", "material", "size", "year"]:
        v = sp.get(k) or ""
        if v and not re.search(re.escape(v), body, re.I) and len(body) + len(v) + len(" ".join(tailw)) + 8 <= 80:
            body += " " + v
    new = re.sub(r"\s+", " ", " ".join([body] + tailw)).strip() + " Japan"
    new = title_make.no_waste(new)
    dropped = []
    if style == "chara":
        for w in [mk_w, kuji]:
            if len(new) > 80 and w:
                new = title_make.no_waste(re.sub(r"\s+", " ", new.replace(w, " ", 1)).strip()); dropped += w.lower().split()
    # 今のタイトルの言葉が消えていないか（Used・From・Japan は外してよい）
    def words(s): return [w.lower().strip(",.!()") for w in s.split() if w.lower().strip(",.!()") not in ("used", "from", "japan", "")]
    cw, nw = words(cur), words(new)
    lost = [w for w in set(cw) if cw.count(w) > nw.count(w) and not (w in nw)]
    lost = [w for w in lost if w not in dropped]
    if lost or len(new) > 80:
        # 消える言葉があるときは並べ直さず、最後を Japan にするだけ
        new2 = title_make.no_waste(cur)
        return new2, {"消えるので並べ直さない": lost}
    return new, {}


def plan(x):
    e = (eng.get(x["SKU"]) or {}).get("英語") or {}
    jp = (eng.get(x["SKU"]) or {}).get("商品名", "")
    return shape(x["タイトル"], e, jp)


if __name__ != "__main__":
    pass
else:
  eng = json.load(open(D + "/data/フィギュア/出品の英語.json"))
  rows = [x for x in csv.DictReader(open(D + "/台帳.csv", encoding="utf-8-sig")) if x["状態"] == "出品中"]
  out = []
  for x in rows:
      new, note = plan(x)
      out.append({"SKU": x["SKU"], "今": x["タイトル"], "案": new, "今の文字数": len(x["タイトル"]), "案の文字数": len(new), **note})
  json.dump({"時刻": "2026-12-19 07:2x JST", "説明": "12/19 07:17 オーナーの指示の案（読むだけ・eBay は変えていない）", "案": out}, open(D + "/data/判定/タイトルの形の案.json", "w"), ensure_ascii=False, indent=1)
  import statistics as st
  ch = [o for o in out if o["今"] != o["案"]]
  print(len(out), "変わる", len(ch), "並べ直さない", sum(1 for o in out if "消えるので並べ直さない" in o), "平均", round(st.mean(o["今の文字数"] for o in out)), "→", round(st.mean(o["案の文字数"] for o in out)))
  for o in out[:98]:
      print(o["SKU"]); print("  今:", o["今"]); print("  案:", o["案"], len(o["案"]), o.get("消えるので並べ直さない", ""))
