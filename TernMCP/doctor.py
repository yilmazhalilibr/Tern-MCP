"""Health check for the Tern <-> OpenCode link: TernMCP server, opencode-link.js, plugin/tern.js and the
OpenCode server on 127.0.0.1:6274. Reads state and logs only; sends no model request.

Run:  python doctor.py [--hours N]      N = how far back the logs are read (default 24)
Exit code 1 when something is broken (HATA lines); UYARI lines alone exit 0.

The shared log (logs/tern-link.jsonl) has one JSON object per line: t (local time), src, pid, level, event.
  src=link    opencode-link.js   sent (message went to OpenCode), turn (how it ended: stop, ms, first_ms, tokens,
                                 warns = the ⚠ lines shown in the chat, error = stack), autostart, models
  src=server  server.py          start, ask, answer (ok, secs, waited, model, session, cost, exit, error),
                                 cancelled, bad_json, bad_request, send_failed, bench_write_failed, stop
  src=plugin  plugin/tern.js     config (what OpenCode got per directory), config_error (a skipped file)
"""
import glob, json, msvcrt, os, re, shutil, subprocess, sys, time, urllib.request
from collections import Counter
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
PORT = 6274
BASE = f"http://127.0.0.1:{PORT}"
SERVER = os.path.join(HERE, "server.py")
LOG = os.environ.get("TERN_LINK_LOG") or os.path.join(HERE, "logs", "tern-link.jsonl")
OC_DATA = os.path.join(HOME, ".local", "share", "opencode")
HOURS = float(sys.argv[sys.argv.index("--hours") + 1]) if "--hours" in sys.argv else 24
SINCE = datetime.now() - timedelta(hours=HOURS)
STUCK_MINUTES = 15  # longer than any call may run (TernMCP: 10 min)
marks = Counter()  # how many lines of each kind were printed
started = None  # when the OpenCode server on PORT started; set by opencode()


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
        r = subprocess.run([sys.executable, SERVER], input=hello, capture_output=True, text=True, encoding="utf-8",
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
        out = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Process -Id (Get-NetTCPConnection -LocalPort {PORT} "
                              "-State Listen)[0].OwningProcess).StartTime.ToString('s')"], capture_output=True, text=True, timeout=30)
        started = datetime.fromisoformat(out.stdout.strip())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    say("ok", f"çalışıyor, sürüm {health.get('version')}" + (f", {started:%Y-%m-%d %H:%M} tarihinden beri" if started else ""))
    # OpenCode reads tern.js once, at its start, and keeps the TernMCP processes it has already started
    for path in (os.path.join(HOME, ".config", "opencode", "plugin", "tern.js"), SERVER):
        if started and os.path.isfile(path) and datetime.fromtimestamp(os.path.getmtime(path)) > started:
            say("UYARI", f"{os.path.basename(path)} sunucu açıldıktan sonra değişmiş: sunucu yeniden başlatılana kadar eski hali çalışır")
    cfg = get("/config") or {}
    say("ok" if cfg.get("snapshot") is False else "HATA",
        f"snapshot: {cfg.get('snapshot')} (false olmalı; açıkken büyük klasörde her mesaj dakikalar sürer)")
    cmd = ((cfg.get("mcp") or {}).get("TernMCP") or {}).get("command") or []
    say("ok" if len(cmd) > 1 and os.path.isfile(cmd[1]) else "HATA",
        f"TernMCP komutu: {' '.join(cmd) or 'yok (plugin/tern.js yüklenmemiş)'}")
    mcp = get("/mcp") or {}
    status = (mcp.get("TernMCP") or {}).get("status")
    say("ok" if status == "connected" else "HATA", f"MCP TernMCP: {status or 'listede yok'} {(mcp.get('TernMCP') or {}).get('error', '')}")
    for name, st in mcp.items():
        if name != "TernMCP" and st.get("status") not in ("connected", "disabled"):
            say("bilgi", f"MCP {name}: {st.get('status')} {str(st.get('error', ''))[:80]} (programı kapalıysa normal)")
    locks = glob.glob(os.path.join(OC_DATA, "snapshot", "*", "index.lock")) + \
        glob.glob(os.path.join(OC_DATA, "snapshot", "*", "*", "index.lock"))
    for lock in locks:
        age = (time.time() - os.path.getmtime(lock)) / 60
        if age > 10:
            say("UYARI", f"{int(age)} dk önceden kalmış git kilidi (silinebilir): {lock}")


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


sys.stdout.reconfigure(encoding="utf-8", errors="replace")
for section in (files, ternmcp, opencode, logs, opencode_log):
    section()
print(f"\nSONUÇ: {marks['HATA']} hata, {marks['UYARI']} uyarı" + ("" if marks["HATA"] or marks["UYARI"] else " (sorun yok)"))
sys.exit(1 if marks["HATA"] else 0)
