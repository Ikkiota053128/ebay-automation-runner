"""指揮役（12/01 13:12 オーナー「はい」）：GitHub の定時実行が落ちても、決めた時刻どおりに仕事を動かす。
- 各 workflow の cron（UTC・今の時刻表のまま）を読み、その時刻を5分過ぎても、その時刻のあとに1回も動いていない仕事だけを動かす（定時実行が動いた回は動かさない＝二重にしない）。
- 1回およそ5時間40分動き続け、終わる前に次の指揮役を動かす。指揮役自身も cron（6時間おき）と、受注の通知・朝の報告の見張りで起こし直される。
- 秘密の情報は使わない（GitHub の動かす権限 GH_TOKEN だけ）。ログには仕事の名前と時刻だけ出す。"""
import datetime as dt, glob, json, os, re, subprocess, sys, time

REPO = os.environ.get("GITHUB_REPOSITORY", "Ikkiota053128/ebay-automation-runner")
WF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".github", "workflows")
ME = "conductor.yml"
RUN_MIN = float(os.environ.get("CONDUCTOR_MINUTES", "340"))
LATE = 5        # 予定の時刻から何分待ってから動かすか（定時実行に先にまかせる）
LOOKBACK = 90   # 何分前までの予定を見るか（古い回はさかのぼらない）


def field_ok(spec, v, lo, hi):
    for part in spec.split(","):
        step = 1
        if "/" in part:
            part, s = part.split("/")
            step = int(s)
        if part == "*":
            a, b = lo, hi
        elif "-" in part:
            a, b = map(int, part.split("-"))
        else:
            a = b = int(part)
            if step > 1:
                b = hi
        if a <= v <= b and (v - a) % step == 0:
            return True
    return False


def cron_ok(expr, t):
    m, h, dom, mon, dow = expr.split()
    return (field_ok(m, t.minute, 0, 59) and field_ok(h, t.hour, 0, 23) and field_ok(dom, t.day, 1, 31)
            and field_ok(mon, t.month, 1, 12) and field_ok(dow, (t.weekday() + 1) % 7, 0, 6))


def load():
    jobs = {}
    for f in sorted(glob.glob(os.path.join(WF, "*.yml"))):
        name = os.path.basename(f)
        if name == ME:
            continue
        crons = re.findall(r"""cron:\s*["']([^"']+)["']""", open(f, encoding="utf-8").read())
        if crons:
            jobs[name] = crons
    return jobs


def gh(*args):
    return subprocess.run(["gh", "api"] + list(args), capture_output=True, text=True, timeout=60)


def last_created(name):
    r = gh("repos/%s/actions/workflows/%s/runs?per_page=1" % (REPO, name), "-q", ".workflow_runs[0].created_at // \"\"")
    s = r.stdout.strip()
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def dispatch(name):
    r = gh("-X", "POST", "repos/%s/actions/workflows/%s/dispatches" % (REPO, name), "-f", "ref=main")
    return r.returncode == 0, (r.stderr or "")[:200]


def inbox_sha(path="data/手動/受付.json"):
    """12/15 08:58 オーナー「判定早くして！」：手動の出品の受付（data/手動/受付.json）が変わったかを1分ごとに見る（データ置き場の鍵は読むだけに使い、ログに出さない）"""
    tok = os.environ.get("DATA_TOKEN", "")
    if not tok:
        return None
    import urllib.request, urllib.parse
    u = "https://api.github.com/repos/Ikkiota053128/ebay-automation/commits?per_page=1&path=" + urllib.parse.quote(path)
    req = urllib.request.Request(u, headers={"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        d = json.loads(r.read().decode())
    return d[0]["sha"] if d else None


def main():
    t0 = time.time()
    try:
        seen = inbox_sha()
    except Exception:
        seen = None
    try:   # 12/15 10:29 オーナー「反映させた後画面にもすぐ反映させて！」：管理画面からの直し（data/手動/編集待ち.json）もすぐ動かす
        seen_e = inbox_sha("data/手動/編集待ち.json")
    except Exception:
        seen_e = None
    jobs = load()
    print("指揮役 開始 %s UTC・見る仕事 %d本" % (dt.datetime.utcnow().strftime("%m/%d %H:%M"), len(jobs)), flush=True)
    done = set()
    last_reload = time.time()
    while time.time() - t0 < RUN_MIN * 60:
        now = dt.datetime.now(dt.timezone.utc).replace(second=0, microsecond=0)
        if time.time() - last_reload > 600:   # 12/17 17:08：新しく足した仕事（figure_sweep2・3 など）も見るように、10分ごとに読み直す
            last_reload = time.time()
            try:
                subprocess.run(["git", "pull", "-q"], cwd=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."), capture_output=True, timeout=60)
                nj = load()
                if set(nj) != set(jobs):
                    print("%s UTC 仕事を読み直した %d本 → %d本" % (now.strftime("%H:%M"), len(jobs), len(nj)), flush=True)
                jobs = nj
            except Exception as e:
                print("読み直せない %s" % str(e)[:80], flush=True)
        for name, crons in jobs.items():
            # 予定の時刻（LATE 分より前・LOOKBACK 分以内）のうち、いちばん新しいもの
            slot = None
            for k in range(LATE, LOOKBACK + 1):
                t = now - dt.timedelta(minutes=k)
                if any(cron_ok(c, t) for c in crons):
                    slot = t
                    break
            if not slot or (name, slot) in done:
                continue
            done.add((name, slot))
            try:
                lc = last_created(name)
            except Exception as e:
                print("読めない %s %s" % (name, str(e)[:100]), flush=True)
                continue
            if lc and lc >= slot - dt.timedelta(minutes=1):
                continue   # 予定の回は動いている
            ok, err = dispatch(name)
            print("%s UTC 動かした %s（予定 %s・前の回 %s）%s" % (now.strftime("%H:%M"), name, slot.strftime("%H:%M"),
                  lc.strftime("%m/%d %H:%M") if lc else "なし", "" if ok else "失敗 " + err), flush=True)
        try:   # 手動の出品が届いたら、10分を待たずにすぐ受付（→ 判定と出品）を動かす
            sha = inbox_sha()
            if sha and seen and sha != seen:
                ok, err = dispatch("manual_intake.yml")
                print("%s UTC 手動の出品が届いた → 受付を動かした %s" % (now.strftime("%H:%M"), "" if ok else "失敗 " + err), flush=True)
            if sha:
                seen = sha
            sha_e = inbox_sha("data/手動/編集待ち.json")
            if sha_e and seen_e and sha_e != seen_e:
                ok, err = dispatch("listing_edit.yml")
                print("%s UTC 管理画面の直しが届いた → 出品の編集を動かした %s" % (now.strftime("%H:%M"), "" if ok else "失敗 " + err), flush=True)
            if sha_e:
                seen_e = sha_e
        except Exception as e:
            print("受付を読めない %s" % str(e)[:80], flush=True)
        time.sleep(60 - time.time() % 60 + 2)
    ok, err = dispatch(ME)
    print("指揮役 交代（次を動かした %s）" % ("OK" if ok else "失敗 " + err), flush=True)


if __name__ == "__main__":
    main()
