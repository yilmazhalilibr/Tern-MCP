"""Health check for the Tern <-> OpenCode link: TernMCP server, opencode-link.js, plugin/tern.js and the
OpenCode server on 127.0.0.1:6274. Reads state and logs only; sends no model request.

Run:  python doctor.py [--hours N] [--fix]   N = log lookback hours (default 24); --fix applies safe repairs
Exit code 1 when something is broken (HATA lines); UYARI lines alone exit 0.

The shared log (logs/tern-link.jsonl) has one JSON object per line: t (local time), src, pid, level, event.
  src=link    opencode-link.js   sent (message went to OpenCode), turn (how it ended: stop, ms, first_ms, tokens,
                                 warns = the ⚠ lines shown in the chat, error = stack), autostart, models
  src=server  server.py          start, ask, answer (ok, secs, waited, model, session, cost, exit, error),
                                 cancelled, bad_json, bad_request, send_failed, bench_write_failed, stop
  src=plugin  plugin/tern.js     config (what OpenCode got per directory), config_error (a skipped file)
"""
import glob, hashlib, json, msvcrt, os, re, shutil, socket, sqlite3, subprocess, sys, time, urllib.parse, urllib.request
from collections import Counter
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
PORT = 6274
BASE = f"http://127.0.0.1:{PORT}"
SERVER = os.path.join(HERE, "server.py")
LOG = os.environ.get("TERN_LINK_LOG") or os.path.join(HERE, "logs", "tern-link.jsonl")
LAST_REPORT_LOG = os.path.join(HERE, "logs", "doctor-last.log")
OPEN9_APP = r"C:\Github\Open9\app-window.py"
OC_DATA = os.path.join(HOME, ".local", "share", "opencode")
HOURS = float(sys.argv[sys.argv.index("--hours") + 1]) if "--hours" in sys.argv else 24
FIX = "--fix" in sys.argv  # apply safe fixes: sync copies, start dead services, update 9router/wreq-js
SINCE = datetime.now() - timedelta(hours=HOURS)
STUCK_MINUTES = 15  # longer than any call may run (TernMCP: 10 min)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0
marks = Counter()  # how many lines of each kind were printed
started = None  # when the OpenCode server on PORT started; set by opencode()


def _python_exe():
    if os.name == "nt":
        cand = os.path.join(os.path.dirname(sys.executable), "python.exe")
        if os.path.isfile(cand):
            return cand
    return sys.executable


def _run_silent(argv, **kwargs):
    kwargs.setdefault("creationflags", NO_WINDOW)
    if "input" not in kwargs:
        kwargs.setdefault("stdin", subprocess.DEVNULL)
    return subprocess.run(argv, **kwargs)


def say(mark, text):
    marks[mark] += 1
    print(f"  {mark:5} {text}")


def get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=10) as r:
            return json.load(r)
    except (OSError, ValueError):
        return None


def minutes_ago(t):
    return (datetime.now() - datetime.strptime(t, "%Y-%m-%d %H:%M:%S")).total_seconds() / 60


def files():
    print("Dosyalar")
    for path in (SERVER, os.path.join(HERE, "omp-overlay.yml"),
                 os.path.join(HOME, ".config", "opencode", "plugin", "tern.js"),
                 os.path.join(HOME, ".omp", "agent", "extensions", "opencode-link.js")):
        say("ok" if os.path.isfile(path) else "HATA", path)
    for exe in ("omp", "opencode"):
        say("ok" if shutil.which(exe) else "HATA", f"{exe}: {shutil.which(exe) or 'PATH içinde yok'}")


def ternmcp():
    print("TernMCP sunucusu")
    hello = '{"jsonrpc":"2.0","id":1,"method":"initialize"}\n{"jsonrpc":"2.0","id":2,"method":"tools/list"}\n'
    try:  # starts it and lists its tools: no omp run, and this probe's own log lines go nowhere
        r = _run_silent([_python_exe(), SERVER], input=hello, capture_output=True, text=True, encoding="utf-8",
                        timeout=30, env={**os.environ, "TERN_LINK_LOG": os.devnull})
        init, listed = (json.loads(line)["result"] for line in r.stdout.splitlines())
        tools = [t["name"] for t in listed["tools"]]
        say("ok" if tools == ["ask"] else "HATA", f"server.py {init['serverInfo']['version']} cevap veriyor, araçlar: {tools}")
    except Exception as e:  # whatever stops it from answering is the finding
        say("HATA", f"server.py cevap vermiyor: {type(e).__name__}: {e}")
    try:
        with open(os.path.join(HERE, "run.lock"), "a") as f:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        say("ok", "şu an çalışan Tern çağrısı yok")
    except OSError:
        say("bilgi", "şu an bir Tern çağrısı çalışıyor (run.lock tutuluyor)")
    try:
        with open(os.path.join(HERE, "model_status.json"), encoding="utf-8") as f:
            benched = {m: t for m, t in json.load(f).items() if t > time.time()}
    except (OSError, ValueError, AttributeError, TypeError):
        benched = {}
    for model, until in benched.items():
        say("UYARI", f"{model} hata verdiği için {int((until - time.time()) / 60) + 1} dk daha kullanılmayacak")
    if not benched:
        say("ok", "hata yüzünden bekletilen model yok")


def opencode():
    global started
    print(f"OpenCode sunucusu ({BASE})")
    health = get("/global/health")
    if not health:
        return say("HATA", f"çalışmıyor. Tern açılınca kendisi başlatır; elle: opencode serve --port {PORT} --hostname 127.0.0.1")
    try:  # local start time of the process listening on the port
        out = _run_silent(["powershell", "-NoProfile", "-Command", f"(Get-Process -Id (Get-NetTCPConnection -LocalPort {PORT} "
                           "-State Listen)[0].OwningProcess).StartTime.ToString('s')"], capture_output=True, text=True, timeout=30)
        started = datetime.fromisoformat(out.stdout.strip())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    say("ok", f"çalışıyor, sürüm {health.get('version')}" + (f", {started:%Y-%m-%d %H:%M} tarihinden beri" if started else ""))
    # OpenCode reads tern.js once, at its start, and keeps the TernMCP processes it has already started
    for path in (os.path.join(HOME, ".config", "opencode", "plugin", "tern.js"), SERVER):
        if started and os.path.isfile(path) and datetime.fromtimestamp(os.path.getmtime(path)) > started:
            say("UYARI", f"{os.path.basename(path)} sunucu açıldıktan sonra değişmiş: sunucu yeniden başlatılana kadar eski hali çalışır")
    cfg = get(f"/config?directory={urllib.parse.quote(HOME)}") or {}
    say("ok" if cfg.get("snapshot") is False else "HATA",
        f"snapshot: {cfg.get('snapshot')} (false olmalı; açıkken büyük klasörde her mesaj dakikalar sürer)")
    # V2'de /config transform registry'yi yansıtmaz (mcp bölümü yok); TernMCP kaydı
    # plugin'in tern-link.jsonl'daki config olayından doğrulanır.
    rows = read_log() or []
    loaded = [e for e in rows if e["src"] == "plugin" and e["event"] == "config"]
    terncmd = (loaded[-1].get("ternmcp") or "") if loaded else ""
    say("ok" if terncmd else "HATA",
        f"TernMCP komutu (plugin config kaydı): {terncmd or 'yok (plugin/tern.js yüklenmemiş)'}")
    mcp = get(f"/mcp?directory={urllib.parse.quote(HOME)}") or {}
    if isinstance(mcp, dict) and mcp:
        for name, st in mcp.items():
            if isinstance(st, dict):
                say("bilgi", f"MCP {name}: {st.get('status')} {str(st.get('error', ''))[:80]}")
    locks = glob.glob(os.path.join(OC_DATA, "snapshot", "*", "index.lock")) + \
        glob.glob(os.path.join(OC_DATA, "snapshot", "*", "*", "index.lock"))
    for lock in locks:
        age = (time.time() - os.path.getmtime(lock)) / 60
        if age > 10:
            say("UYARI", f"{int(age)} dk önceden kalmış git kilidi (silinebilir): {lock}")

    # OpenCode Desktop V2 CLI check (bundled opencode-cli.exe)
    oc2 = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "ai.opencode.desktop", "resources", "opencode-cli.exe")
    if os.path.isfile(oc2):
        try:
            ver = _run_silent([oc2, "--version"], cwd=HOME, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10).stdout.strip()
            pl_r = _run_silent([oc2, "plugin", "list"], cwd=HOME, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
            mc_r = _run_silent([oc2, "mcp", "list"], cwd=HOME, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
            pl = pl_r.stdout + "\n" + pl_r.stderr
            mc = mc_r.stdout + "\n" + mc_r.stderr
            pl_ok = "tern-link" in pl
            mc_ok = "TernMCP" in mc and "connected" in mc
            say("ok" if (pl_ok and mc_ok) else "UYARI",
                f"OpenCode Desktop V2 ({ver or '?'}): plugin tern-link={'ok' if pl_ok else 'YOK'}, MCP TernMCP={'connected' if mc_ok else 'bağlı değil'}")
        except (OSError, subprocess.TimeoutExpired):
            say("bilgi", "OpenCode Desktop V2 CLI kontrolü zaman aşımına uğradı")


def read_log():
    rows = []
    try:
        with open(LOG, encoding="utf-8") as f:
            for line in f:
                try:
                    e = json.loads(line)
                    if datetime.strptime(e["t"], "%Y-%m-%d %H:%M:%S") >= SINCE and e["src"] and e["event"]:
                        rows.append(e)
                except (ValueError, KeyError, TypeError):
                    continue  # a half-written line
    except OSError:
        return None
    return rows


def logs():
    print(f"Kayıtlar, son {HOURS:g} saat ({LOG})")
    rows = read_log()
    if rows is None:
        return say("UYARI", "kayıt dosyası yok: Tern'i yeniden başlatıp bir mesaj gönder")
    turns = [e for e in rows if e["src"] == "link" and e["event"] == "turn"]
    answers = [e for e in rows if e["src"] == "server" and e["event"] == "answer"]
    firsts = sorted(e["first_ms"] for e in turns if e.get("first_ms"))
    speed = f", ilk token ortanca {firsts[len(firsts) // 2] / 1000:.1f} sn, en uzun {firsts[-1] / 1000:.1f} sn" if firsts else ""
    say("ok", f"Tern -> OpenCode: {len(turns)} mesaj, {sum(e.get('level') != 'info' for e in turns)} tanesi uyarılı/hatalı{speed}")
    say("ok", f"OpenCode -> Tern (TernMCP): {len(answers)} çağrı, {sum(not e.get('ok') for e in answers)} hatalı, "
              f"{sum(e['event'] == 'cancelled' for e in rows)} iptal")
    loaded = [e for e in rows if e["src"] == "plugin" and e["event"] == "config"]
    if loaded:
        say("ok", f"plugin/tern.js en son {loaded[-1]['t']} yüklendi ({loaded[-1].get('dir')})")

    slow = sum(ms > 30000 for ms in firsts)
    if slow:
        say("UYARI", f"{slow} mesajda ilk token 30 sn'den geç geldi")
    # started but never finished: the turn hung, or its process was closed mid-answer
    ended = {e.get("id") for e in turns}
    for e in rows:
        if e["event"] == "sent" and e.get("id") not in ended and minutes_ago(e["t"]) > STUCK_MINUTES:
            say("UYARI", f"{e['t']} gönderilen mesajın sonu yok (takıldı ya da Tern cevap bitmeden kapandı): {e.get('model')} {e.get('oc')}")
    closed = {(e["pid"], e.get("id")) for e in rows if e["event"] in ("answer", "cancelled")}
    for e in rows:
        if e["event"] == "ask" and (e["pid"], e.get("id")) not in closed and minutes_ago(e["t"]) > STUCK_MINUTES:
            say("UYARI", f"{e['t']} başlayan TernMCP çağrısının sonu yok (sunucusu öldürülmüş olabilir): pid {e['pid']}")
    for file in sorted({e.get("file") for e in rows if e["event"] == "config_error"}):
        say("UYARI", f"plugin/tern.js bu dosyayı okuyamadı, atladı: {file}")

    bad = [e for e in rows if e.get("level") in ("warn", "error")]
    if not bad:
        return say("ok", "uyarı ya da hata kaydı yok")
    counts = Counter(f"{e['src']}/{e['event']}/{e['level']}" for e in bad)
    say("UYARI" if any(e["level"] == "error" for e in bad) else "bilgi",
        "uyarı/hata kayıtları: " + ", ".join(f"{k} x{n}" for k, n in counts.most_common()))
    for e in bad[-8:]:
        what = e.get("error") or " | ".join(e.get("warns") or []) or e.get("line") or ""
        print(f"          {e['t']} {e['src']}/{e['event']}: {' '.join(str(what).split())[:150]}")


def opencode_log():
    path = os.path.join(OC_DATA, "log", "opencode.log")
    print(f"OpenCode'un kendi kaydı, son {HOURS:g} saat ({path})")
    errors, snaps = [], []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if "level=ERROR" not in line and "failed to add snapshot" not in line:
                    continue
                stamp = re.match(r"timestamp=(\S+)", line)
                try:  # the log is in UTC
                    when = datetime.fromisoformat(stamp[1]).astimezone().replace(tzinfo=None)
                except (TypeError, ValueError):
                    continue
                if when < SINCE:
                    continue
                if "failed to add snapshot" in line:
                    snaps.append(when)
                elif "error=Aborted" not in line:  # Aborted = Esc or our own stop of a retry loop
                    errors.append(f"{when:%Y-%m-%d %H:%M:%S} {line.split(' ', 3)[-1].strip()[:150]}")
    except OSError:
        return say("bilgi", "okunamadı")
    # each of these was a slow git scan of the whole cwd around a step; with snapshot off there must be none, so
    # only the ones since this server started are a problem (older ones are from before a fix or restart)
    new = [t for t in snaps if started and t >= started]
    if new:
        say("UYARI", f"sunucu açıldığından beri {len(new)} kez 'failed to add snapshot' (sonuncusu {new[-1]:%H:%M}): "
                     "snapshot yavaşlığı geri gelmiş")
    if len(snaps) > len(new):
        old = snaps[:len(snaps) - len(new)]
        say("bilgi", f"{len(old)} eski 'failed to add snapshot' kaydı, sonuncusu {old[-1]:%Y-%m-%d %H:%M} "
                     f"({'sunucunun şimdiki açılışından önce' if started else 'sunucunun açılış saati bilinmiyor'})")
    say("bilgi" if errors else "ok", f"{len(errors)} hata satırı (iptaller hariç)")
    for line in errors[-5:]:
        print(f"          {line}")



def _dlog(msg):
    try:
        log_dir = os.path.join(HERE, "logs")
        os.makedirs(log_dir, exist_ok=True)
        path = os.path.join(log_dir, "doctor.log")
        if os.path.isfile(path) and os.path.getsize(path) > 2_000_000:
            os.replace(path, path + ".1")
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except OSError:
        pass


def _get2(url, headers=None, timeout=15):
    try:
        req = urllib.request.Request(url, headers=headers or {})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace") or "{}")
    except Exception:
        return None, {}


def _ver_tuple(v):
    parts = [int(x) for x in re.findall(r"\d+", str(v or ""))[:3]]
    return tuple(parts + [0] * (3 - len(parts)))


def _npm_latest(pkg):
    try:
        r = _run_silent(["cmd", "/c", "npm", "view", pkg, "version"], capture_output=True, text=True, timeout=40)
        v = r.stdout.strip().splitlines()
        return v[0].strip() if r.returncode == 0 and v else None
    except Exception:
        return None


def _pkg_version(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("version")
    except (OSError, ValueError):
        return None


def _port_pids(port):
    try:
        r = _run_silent(["powershell", "-NoProfile", "-Command",
                         f"(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue).OwningProcess | Sort-Object -Unique"],
                        capture_output=True, text=True, timeout=30)
        return [int(x) for x in r.stdout.split() if x.strip().isdigit()]
    except Exception:
        return []


def _kill_port(port):
    for pid in _port_pids(port):
        _run_silent(["powershell", "-NoProfile", "-Command", f"Stop-Process -Id {pid} -Force -ErrorAction SilentlyContinue"], timeout=30)
        _dlog(f"killed pid {pid} on port {port}")


def _start_detached(argv, cwd=None):
    flags = NO_WINDOW | NEW_GROUP
    subprocess.Popen(argv, cwd=cwd, creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _open9_action(action, timeout=60):
    if not os.path.isfile(OPEN9_APP):
        return False
    r = _run_silent([_python_exe(), OPEN9_APP, action], cwd=os.path.dirname(OPEN9_APP),
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode == 0


def _sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _node_ok(path):
    try:
        return _run_silent(["node", "--check", path], capture_output=True, timeout=30).returncode == 0
    except Exception:
        return None


def updates():
    print("Güncellemeler / kendi kendini onarma")
    # 1) plugin load failures since the serve started (OpenCode update breaking tern.js)
    fails = 0
    last_fail = ""
    try:
        with open(os.path.join(OC_DATA, "log", "opencode.log"), encoding="utf-8", errors="replace") as f:
            for line in f:
                if "failed to load plugin" not in line or "tern.js" not in line:
                    continue
                stamp = re.match(r"timestamp=(\S+)", line)
                try:
                    when = datetime.fromisoformat(stamp[1]).astimezone().replace(tzinfo=None)
                except (TypeError, ValueError, AttributeError):
                    continue
                if started and when >= started:
                    fails += 1
                    last_fail = f"{when:%Y-%m-%d %H:%M}"
    except OSError:
        pass
    if fails:
        say("HATA", f"plugin/tern.js sunucu açıldığından beri {fails} kez yüklenemedi (son {last_fail}). "
                    "OpenCode plugin API'si değişmiş olabilir; Open9 README 'OpenCode güncellemesi kırarsa' bölümüne bak.")
    else:
        say("ok", "plugin yükleme hatası yok (sunucu açılışından beri)")

    # 2) file format + installed/repo copy sync
    tern_inst = os.path.join(HOME, ".config", "opencode", "plugin", "tern.js")
    tern_repo = r"D:\Github\Tern-MCP\opencode\plugin\tern.js"
    link_inst = os.path.join(HOME, ".omp", "agent", "extensions", "opencode-link.js")
    link_repo = r"D:\Github\Tern-MCP\omp\extensions\opencode-link.js"
    shim_py = r"C:\Github\Open9\footer-shim.py"
    for label, path, needles in (
        ("tern.js (kurulu)", tern_inst, ("export default", '"tern-link"')),
        ("opencode-link.js (kurulu)", link_inst, ("free-chain", "ocz?")),
    ):
        try:
            content = open(path, encoding="utf-8").read()
            missing = [n for n in needles if n not in content]
            say("HATA" if missing else "ok", f"{label}: {'eksik: ' + ', '.join(missing) if missing else 'format/bicerim tamam'}")
        except OSError:
            say("HATA", f"{label}: okunamadı: {path}")
        chk = _node_ok(path)
        if chk is False:
            say("HATA", f"{label}: node --check başarısız")
    srv_repo = r"D:\Github\Tern-MCP\TernMCP\server.py"
    doc_repo = r"D:\Github\Tern-MCP\TernMCP\doctor.py"
    for label, inst_path, repo_path in (
        ("tern.js", tern_inst, tern_repo),
        ("opencode-link.js", link_inst, link_repo),
        ("server.py", SERVER, srv_repo),
        ("doctor.py", os.path.abspath(__file__), doc_repo),
    ):
        if not (os.path.isfile(inst_path) and os.path.isfile(repo_path)):
            continue
        if _sha(inst_path) == _sha(repo_path):
            say("ok", f"{label}: kurulu/repo kopyaları aynı")
        elif FIX:
            shutil.copy2(repo_path, inst_path)
            _dlog(f"synced {label}: repo -> kurulu kopya")
            say("ok", f"{label}: kopya farkı eşitlendi (repo -> kurulu)")
            if label in ("tern.js", "server.py"):
                say("UYARI", f"{label} değişti: OpenCode serve yeniden başlatılana kadar eski kopya çalışır (elle restart)")
        else:
            say("UYARI", f"{label}: kurulu/repo kopyaları farklı (doctor --fix eşitler)")

    # 3) OpenCode serve + 9router + footer shim health (start silently only when dead and --fix)
    if not get("/global/health"):
        if FIX:
            if not _open9_action("start-opencode", timeout=30):
                _start_detached(["cmd", "/c", "opencode serve --port 6274 --hostname 127.0.0.1"], cwd=HOME)
                time.sleep(3)
            _dlog("started opencode serve on 6274")
            ok_oc = bool(get("/global/health"))
            say("ok" if ok_oc else "HATA", "opencode serve başlatıldı" if ok_oc else "opencode serve başlatılamadı")
        else:
            say("UYARI", "opencode serve 6274 cevap vermiyor (yukarıdaki OpenCode bölümüne bak)")

    r_status, _ = _get2("http://127.0.0.1:20128/v1/models", timeout=5)
    if r_status != 200:
        if FIX:
            _open9_action("start-9router", timeout=30)
            time.sleep(2)
            r_status, _ = _get2("http://127.0.0.1:20128/v1/models", timeout=5)
            _dlog("started 9router on 20128")
            say("ok" if r_status == 200 else "HATA", "9router (20128) sessiz başlatıldı" if r_status == 200 else "9router (20128) başlatılamadı")
        else:
            say("UYARI", "9router (20128) cevap vermiyor (doctor --fix veya Open9 UI başlatır)")

    s, mj = _get2("http://127.0.0.1:20129/v1/models", timeout=8)
    shim_ids = [m.get("id") for m in mj.get("data", [])] if isinstance(mj, dict) else []
    if s == 200 and "free-chain" in shim_ids:
        say("ok", "footer-shim (20129) çalışıyor, free-chain listede")
    elif FIX and os.path.isfile(shim_py):
        if not _open9_action("start-shim", timeout=30):
            _start_detached([_python_exe(), shim_py], cwd=r"C:\Github\Open9")
            time.sleep(2)
        s, mj = _get2("http://127.0.0.1:20129/v1/models", timeout=8)
        shim_ids = [m.get("id") for m in mj.get("data", [])] if isinstance(mj, dict) else []
        _dlog("started footer-shim on 20129")
        say("ok" if s == 200 and "free-chain" in shim_ids else "HATA",
            "footer-shim başlatıldı" if s == 200 and "free-chain" in shim_ids else "footer-shim başlatılamadı")
    else:
        say("UYARI", "footer-shim (20129) cevap vermiyor ya da free-chain listede yok (doctor --fix başlatır)")
    try:
        oc_cfg = json.load(open(os.path.join(HOME, ".config", "opencode", "opencode.json"), encoding="utf-8"))
        base_url = ((oc_cfg.get("provider") or {}).get("9router") or {}).get("options", {}).get("baseURL", "")
        say("ok" if "20129" in base_url else "UYARI", f"OpenCode 9router baseURL: {base_url}")
    except (OSError, ValueError):
        say("UYARI", "opencode.json okunamadı, baseURL kontrol edilemedi")

    # 4) 9router + wreq-js versions (report; --fix updates and restarts 9router silently)
    nine_pkg = os.path.join(os.environ.get("APPDATA", ""), "npm", "node_modules", "9router", "package.json")
    nine_local = _pkg_version(nine_pkg)
    wreq_pkg = os.path.join(os.environ.get("APPDATA", ""), "9router", "runtime", "node_modules", "wreq-js", "package.json")
    wreq_local = _pkg_version(wreq_pkg)
    nine_latest = _npm_latest("9router")
    wreq_latest = _npm_latest("wreq-js")
    nine_behind = bool(nine_local and nine_latest and _ver_tuple(nine_local) < _ver_tuple(nine_latest))
    wreq_behind = bool(wreq_local and wreq_latest and _ver_tuple(wreq_local) < _ver_tuple(wreq_latest))
    say("UYARI" if nine_behind else "ok", f"9router: kurulu {nine_local or '?'}"
        + (f", en güncel {nine_latest} (doctor --fix günceller + restart)" if nine_behind else ", güncel" if nine_latest else ""))
    say("UYARI" if wreq_behind else "ok", f"wreq-js (runtime): kurulu {wreq_local or '?'}"
        + (f", en güncel {wreq_latest} (doctor --fix günceller + restart)" if wreq_behind else ", güncel" if wreq_latest else ""))
    if FIX and (nine_behind or wreq_behind):
        if not _open9_action("stop-9router", timeout=30):
            _kill_port(20128)
        time.sleep(1)
        if nine_behind:
            r = _run_silent(["cmd", "/c", "npm", "install", "-g", "9router@latest"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
            if r.returncode == 0:
                _dlog(f"9router updated to {nine_latest}")
            else:
                err = (r.stderr or r.stdout or "").strip().splitlines()[-1:]
                _dlog(f"9router update FAILED rc={r.returncode}: {err[0] if err else ''}")
                say("HATA", f"9router güncellemesi başarısız (rc={r.returncode})")
        if wreq_behind:
            rt = os.path.dirname(os.path.dirname(wreq_pkg))
            r = _run_silent(["cmd", "/c", "npm", "update", "wreq-js"], cwd=rt,
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
            if r.returncode == 0:
                _dlog(f"wreq-js updated to {wreq_latest}")
            else:
                err = (r.stderr or r.stdout or "").strip().splitlines()[-1:]
                _dlog(f"wreq-js update FAILED rc={r.returncode}: {err[0] if err else ''}")
                say("HATA", f"wreq-js güncellemesi başarısız (rc={r.returncode})")
        if not _open9_action("start-9router", timeout=45):
            _dlog("warning: app-window start-9router failed after update")
        time.sleep(2)
        s2, _ = _get2("http://127.0.0.1:20128/v1/models", timeout=8)
        say("ok" if s2 == 200 else "HATA", "9router güncellenip sessizce yeniden başlatıldı" if s2 == 200 else "9router restart sonrası cevap vermiyor: Open9 UI'dan başlatın")

    # 5) combo presence + local proxy pool health (no model request is sent)
    try:
        data_dir = os.path.join(os.environ.get("APPDATA", ""), "9router")
        mid = open(os.path.join(data_dir, "machine-id"), encoding="utf-8").read().strip()
        sec = open(os.path.join(data_dir, "auth", "cli-secret"), encoding="utf-8").read().strip()
        tok = hashlib.sha256((mid + "9r-cli-auth" + sec).encode()).hexdigest()[:16]
        s, combos = _get2("http://127.0.0.1:20128/api/combos", headers={"x-9r-cli-token": tok})
        combo = next((c for c in combos.get("combos", []) if c.get("name") == "free-chain"), None)
        say("ok" if combo else "UYARI", f"combo free-chain: {len(combo['models'])} halka" if combo else "combo free-chain bulunamadı")
        if combo:
            mids = [m.get("model") if isinstance(m, dict) else m for m in combo.get("models", [])]
            deprecated = [m for m in mids if isinstance(m, str) and "tinsel-alpha-free" in m]
            if deprecated:
                say("bilgi", f"free-chain içinde kullanımdan kalkan model var: {', '.join(deprecated)} (yerine oc/muse-ember-1.1-free)")
    except Exception:
        say("bilgi", "combo kontrolü yapılamadı (9router kapalı olabilir)")

    # 6) Check active local proxy pools (127.0.0.1/localhost) in 9router DB so dead local tunnels are visible
    try:
        db_path = os.path.join(os.environ.get("APPDATA", ""), "9router", "db", "data.sqlite")
        if os.path.isfile(db_path):
            con = sqlite3.connect(db_path)
            rows = con.execute("SELECT data FROM proxyPools WHERE isActive = 1").fetchall()
            con.close()
            dead_local = []
            for (raw_json,) in rows:
                p = json.loads(raw_json or "{}")
                u = urllib.parse.urlparse(p.get("proxyUrl") or "")
                if u.hostname in ("127.0.0.1", "localhost") and u.port:
                    try:
                        with socket.create_connection(("127.0.0.1", u.port), timeout=0.35):
                            pass
                    except OSError:
                        dead_local.append(f"{p.get('name', '?')} (:{u.port})")
            if dead_local:
                say("UYARI", f"9router aktif yerel proxy havuzları kapalı: {', '.join(dead_local)} (502/429 yaratır; proxy uygulamasını açın veya 9router Dashboard'dan kapatın)")
            else:
                say("ok", "9router aktif yerel proxy havuzları erişilebilir")
    except Exception:
        pass


class _TeeStream:
    def __init__(self, orig):
        self._orig = orig
        self.buf = []

    def write(self, s):
        self.buf.append(s)
        if self._orig is not None:
            try:
                self._orig.write(s)
            except Exception:
                pass
        return len(s)

    def flush(self):
        if self._orig is not None:
            try:
                self._orig.flush()
            except Exception:
                pass


_orig_stdout = sys.stdout
if _orig_stdout is not None and hasattr(_orig_stdout, "reconfigure"):
    try:
        _orig_stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
_tee = _TeeStream(_orig_stdout)
sys.stdout = _tee

try:
    mode_lbl = "--fix" if FIX else "salt kontrol"
    print(f"=== Doctor Raporu: {datetime.now():%Y-%m-%d %H:%M:%S} ({mode_lbl}) ===")
    for section in (files, ternmcp, opencode, logs, opencode_log, updates):
        section()
    print(f"\nSONUÇ: {marks['HATA']} hata, {marks['UYARI']} uyarı" + ("" if marks["HATA"] or marks["UYARI"] else " (sorun yok)"))
finally:
    sys.stdout = _orig_stdout
    try:
        os.makedirs(os.path.dirname(LAST_REPORT_LOG), exist_ok=True)
        tmp = LAST_REPORT_LOG + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("".join(_tee.buf))
        os.replace(tmp, LAST_REPORT_LOG)
    except OSError:
        pass
sys.exit(1 if marks["HATA"] else 0)
