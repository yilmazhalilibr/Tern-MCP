"""TernMCP: lets any MCP client (OpenCode, Antigravity, Claude Desktop, Cursor...) ask Tern/omp.

Direction is always client -> omp. omp never calls the client's own models.

Usage:  python server.py [omp flags...]
  No flags = read-only:  --no-tools --tools read,grep,glob
  Any flags replace that default and are passed to every omp call, e.g.
    python server.py --max-cost 0.25                                (full Tern: memory, bash, edit, eval, subagents)
    python server.py --no-tools --tools read,grep,glob,edit,write   (may edit files)
  TERN_MCP_MODELS   comma list of models clients may pick; the first one not benched is the default. Unset =
                    models.txt next to this file (one per line, # comments); neither = any model, omp's default.
                    A model that errors is benched for an hour, so calls don't keep hitting a dead model.
  TERN_MCP_TIMEOUT  seconds per call (default 280; keep it below the client's tool timeout)
  Every run gets omp-overlay.yml (one retry, no silent fallback to another model) and runs one at a time
  across all clients (run.lock), so OpenCode web, TUI and other clients can't stack requests.
  A run that times out, is cancelled by the client (notifications/cancelled) or loses its client (stdin
  closed) is stopped together with everything it started.
  Sessions live in ./sessions so ask(session=...) can continue a conversation.
  Log: logs/tern-link.jsonl, shared with opencode-link.js and tern.js. `python doctor.py` checks the whole link.

Client configs (server name "TernMCP"):
  OpenCode     injected by ~/.config/opencode/plugin/tern.js (tool shows as TernMCP_ask)
  Antigravity  ~/.gemini/config/mcp_config.json, written by install.ps1; needs "timeoutSeconds": 300
               (its default tool timeout is 180 s, shorter than TERN_MCP_TIMEOUT)
  Claude Desktop / Cursor: their "mcpServers" config
    {"mcpServers": {"TernMCP": {"command": "python", "args": ["C:\\Users\\<user>\\TernMCP\\server.py"]}}}
"""
import contextlib, json, msvcrt, os, re, subprocess, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
OMP = json.loads(os.environ.get("TERN_MCP_OMP") or '["omp"]')  # tests point this at a fake omp
OMP_ARGS = sys.argv[1:] or ["--no-tools", "--tools", "read,grep,glob"]
TIMEOUT = int(os.environ.get("TERN_MCP_TIMEOUT", "280"))
_raw = os.environ.get("TERN_MCP_MODELS")
if _raw is None and os.path.isfile(os.path.join(HERE, "models.txt")):
    with open(os.path.join(HERE, "models.txt"), encoding="utf-8-sig") as f:
        _raw = ",".join(line.split("#")[0] for line in f)
MODELS = [m.strip() for m in (_raw or "").split(",") if m.strip()]
BENCH_SECONDS = 3600
OVERLAY = os.path.join(HERE, "omp-overlay.yml")
# ponytail: sessions are never pruned; delete the folder whenever
SESSIONS = os.path.join(HERE, "sessions")
# model -> benched-until (epoch s); shared by every client's server process (last writer wins)
STATUS = os.path.join(HERE, "model_status.json")
RUN_LOCK = os.path.join(HERE, "run.lock")
# one JSON line per event (tests point it elsewhere)
LOG = os.environ.get("TERN_LINK_LOG") or os.path.join(HERE, "logs", "tern-link.jsonl")
# stack frames, Bun's source excerpts and warnings in omp's stderr are noise to the client
NOISE = re.compile(r"\s*(at |Warning:|\d+ \||\^+\s*$)")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
out_lock = threading.Lock()
calls = {}  # tools/call in progress: request id -> {"proc": its omp process or None, "cancelled": bool}


class Cancelled(Exception):
    """The client gave up on the call."""


def log(event, level="info", **data):
    try:  # logging must never break a call
        line = json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "src": "server", "pid": os.getpid(),
                           "level": level, "event": event, **data}, ensure_ascii=False, default=str,
                          separators=(",", ":"))  # the same compact form the JS side writes, so one grep fits all
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except (OSError, ValueError):
        pass


@contextlib.contextmanager
def one_run(deadline, state):
    # every client starts its own server.py, so a file lock (not threading.Lock) keeps omp runs one at a time.
    # Waiting eats into the same deadline as the run, so the client never times out while omp still runs.
    with open(RUN_LOCK, "w") as f:
        while True:
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if state["cancelled"]:
                    raise Cancelled
                if time.time() > deadline - 60:  # under a minute left: not worth starting omp
                    raise TimeoutError("another Tern call is still running; try again later")
                time.sleep(0.5)
        try:
            yield
        finally:
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


DESCRIPTION = (
    "Delegate to Tern (omp), a coding agent on this machine with its own long-term memory per project "
    "(recall/retain/reflect), ~220 skills, subagents (task) and its own models. With the full profile it also has "
    "bash, edit/write, eval (Python/JS), web_search, lsp and ast_edit, plus Tern's MCP servers when reachable "
    "(e.g. unreal-mcp only while the editor runs). Its tools depend on how this server was started "
    "(no flags = read-only: read/grep/glob, no memory). Calls run one at a time; don't fire many in a row. "
    "The reply ends with [session: ID | model: ... | $cost]; pass that ID as `session` to continue."
)


def benched():
    try:
        with open(STATUS, encoding="utf-8") as f:
            return {m: t for m, t in json.load(f).items() if t > time.time()}
    except (OSError, ValueError, AttributeError, TypeError):  # missing, half-written or not a {model: time} map
        return {}


def set_benched(model, on):
    b = benched()
    if on:
        b[model] = time.time() + BENCH_SECONDS
    else:
        b.pop(model, None)
    try:
        with open(STATUS, "w", encoding="utf-8") as f:
            json.dump(b, f)
    except OSError as e:  # bookkeeping must not cost the client an answer it already paid for
        log("bench_write_failed", "error", model=model, error=str(e))


def active():
    b = benched()
    return [m for m in MODELS if m not in b]


def tool():
    props = {
        "prompt": {"type": "string", "description": "Question or task for Tern"},
        "session": {"type": "string", "description": "Session ID from a previous reply, to continue that conversation"},
        "cwd": {"type": "string", "description": "Directory Tern works in (default: the client's)"},
        "model": {"type": "string", "description": "omp model, e.g. anthropic/claude-haiku-5-5 (default: Tern's default)"},
    }
    if MODELS:
        props["model"] = {"type": "string", "enum": active() or MODELS,
                          "description": "Model Tern uses (only models that answered recently; default: the first)"}
    return {"name": "ask", "description": DESCRIPTION,
            "inputSchema": {"type": "object", "properties": props, "required": ["prompt"]}}


def pick_model(model):
    if not MODELS:
        return model
    act = active()
    if model and model not in MODELS:
        raise ValueError(f"model must be one of: {', '.join(act or MODELS)}")
    if model and model not in act:
        raise ValueError(f"{model} failed recently and is benched for up to an hour; use one of: {', '.join(act)}")
    if not act:
        raise ValueError("every allowed model failed in the last hour; try again later")
    return model or act[0]


def kill_tree(p):
    # omp's children (bash, subagents, MCP servers) outlive a plain kill and would keep working
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True,
                   stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)


def run_omp(cmd, deadline, state):
    """-> (exit code, stdout, stderr)"""
    # output goes to files, not pipes: a pipe stays open while any grandchild lives, so reading one to its end
    # can hang long after omp has exited or been killed (measured: a 2 s timeout returned after 12 s)
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as out, \
            tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as err:
        try:
            p = subprocess.Popen(cmd, stdout=out, stderr=err, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
        except FileNotFoundError:
            raise RuntimeError(f"{cmd[0]} not found on PATH") from None
        state["proc"] = p
        if state["cancelled"]:  # cancelled between taking the lock and starting omp
            kill_tree(p)
        try:
            p.wait(max(1, deadline - time.time()))
        except subprocess.TimeoutExpired:
            kill_tree(p)
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(10)
            raise TimeoutError(f"Tern did not finish within {TIMEOUT} s and was stopped") from None
        finally:
            state["proc"] = None
        out.seek(0)
        err.seek(0)
        return p.returncode, out.read(), err.read()


def parse(stdout):
    """omp --mode json output -> (session id, last assistant text, provider/model, cost, error)"""
    sid, text, answered, cost, err = None, "", "?", 0.0, None
    for line in stdout.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        m = e.get("message") or {}
        if e.get("type") == "session":
            sid = e.get("id")
        elif e.get("type") == "message_end" and m.get("role") == "assistant":
            text = "".join(c.get("text", "") for c in m.get("content", []) if c.get("type") == "text") or text
            answered = f'{m.get("provider")}/{m.get("model")}'
            cost += (m.get("usage") or {}).get("cost", {}).get("total", 0)
            err = m.get("errorMessage") or "model error" if m.get("stopReason") == "error" else None
    return sid, text, answered, cost, err


def ask(a, state):
    """-> (text for the client, is_error, details for the log)"""
    if not isinstance(a, dict) or not isinstance(a.get("prompt"), str) or not a["prompt"].strip():
        raise ValueError("prompt (text) is required")
    session = a.get("session")
    # --resume also takes a file path: allow IDs only, so clients can't open Tern's own sessions
    if session and not (isinstance(session, str) and re.fullmatch(r"[0-9a-f-]{8,36}", session)):
        raise ValueError("session must be an ID from a previous reply")
    model = pick_model(a.get("model"))
    cmd = [*OMP, "-p", "--mode", "json", f"--config={OVERLAY}", "--session-dir", SESSIONS, *OMP_ARGS]
    # client values are untrusted: `--flag=value` and `--` keep them from being parsed as omp flags
    for flag, value in (("--resume", session), ("--model", model), ("--cwd", a.get("cwd"))):
        if value:
            cmd.append(f"{flag}={value}")
    cmd += ["--", a["prompt"]]
    if len(subprocess.list2cmdline(cmd)) > 32000:  # Windows refuses longer command lines
        raise ValueError(f"prompt too long ({len(a['prompt'])} chars): write the details to a file and pass its path")
    t0 = time.time()
    with one_run(t0 + TIMEOUT, state):
        waited = time.time() - t0
        code, stdout, stderr = run_omp(cmd, t0 + TIMEOUT, state)
    if state["cancelled"]:
        raise Cancelled
    sid, text, answered, cost, err = parse(stdout)
    failed = bool(err or not text)
    if model in MODELS:
        # ponytail: any failed run benches the model, even when the cause was the task (e.g. --max-cost hit)
        set_benched(model, failed)
    info = {"model": answered, "session": sid, "cost": round(cost, 4), "exit": code, "waited": round(waited, 1),
            "benched": failed and model in MODELS}
    if failed:
        stderr = "\n".join(l for l in stderr.splitlines() if not NOISE.match(l))
        return "\n\n".join(filter(None, [text, err, stderr.strip()[-1500:], f"omp exit {code}"])), True, info
    return f"{text}\n\n[session: {sid} | model: {answered} | ${cost:.4f}]", False, info


def send(id_, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": id_, **({"error": error} if error else {"result": result})}
    try:
        with out_lock:
            print(json.dumps(msg, ensure_ascii=False), flush=True)
    except (OSError, ValueError):  # the client closed its end
        log("send_failed", "warn", id=id_)


def call(id_, p, state):
    a, t0, info = p.get("arguments"), time.time(), {}
    try:
        if p.get("name") != "ask":
            return send(id_, error={"code": -32602, "message": f"unknown tool {p.get('name')}"})
        seen = a if isinstance(a, dict) else {}
        log("ask", id=id_, chars=len(str(seen.get("prompt") or "")),
            **{k: seen[k] for k in ("model", "session", "cwd") if seen.get(k)})
        text, err, info = ask(a, state)
    except Cancelled:
        return log("cancelled", "warn", id=id_, secs=round(time.time() - t0, 1))  # MCP: a cancelled request gets no reply
    except Exception as e:  # bad args, benched model, timeout, omp not on PATH
        text, err = f"{type(e).__name__}: {e}", True
    finally:
        calls.pop(id_, None)
    log("answer", "error" if err else "info", id=id_, ok=not err, secs=round(time.time() - t0, 1), **info,
        **({"error": text[-400:]} if err else {}))
    send(id_, {"content": [{"type": "text", "text": text}], "isError": err})


def cancel(id_):
    state = calls.get(id_)
    if state:
        state["cancelled"] = True
        if state["proc"]:
            kill_tree(state["proc"])


def handle(m):
    meth, id_, params = m.get("method"), m.get("id"), m.get("params") or {}
    if not isinstance(params, dict):
        raise TypeError("params must be an object")
    if id_ is None:  # a notification
        if meth == "notifications/cancelled":
            cancel(params.get("requestId"))
    elif meth == "initialize":
        send(id_, {"protocolVersion": params.get("protocolVersion", "2024-11-05"),
                   "capabilities": {"tools": {}}, "serverInfo": {"name": "TernMCP", "version": "0.4"},
                   "instructions": "Use `ask` to delegate questions or tasks to Tern; reuse the returned session ID for follow-ups."})
    elif meth == "tools/list":
        send(id_, {"tools": [tool()]})
    elif meth == "ping":
        send(id_, {})
    elif meth == "tools/call":  # own thread: slow omp runs must not block ping or a cancel
        calls[id_] = state = {"proc": None, "cancelled": False}
        threading.Thread(target=call, args=(id_, params, state)).start()
    else:
        send(id_, error={"code": -32601, "message": f"method not found: {meth}"})


with contextlib.suppress(OSError):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    if os.path.getsize(LOG) > 5_000_000:  # keep one old file
        os.replace(LOG, LOG + ".1")
sys.stdin.reconfigure(encoding="utf-8", errors="replace")
sys.stdout.reconfigure(encoding="utf-8")
log("start", args=OMP_ARGS, models=len(MODELS), timeout=TIMEOUT)
for line in sys.stdin:
    if not line.strip():
        continue
    try:
        m = json.loads(line)
    except ValueError:
        log("bad_json", "warn", line=line[:200])
        send(None, error={"code": -32700, "message": "parse error"})
        continue
    try:
        if not isinstance(m, dict):
            raise TypeError("a request must be a JSON object")
        handle(m)
    except Exception as e:  # one malformed request must not take the server down
        log("bad_request", "error", error=f"{type(e).__name__}: {e}", line=line[:200])
        send(m.get("id") if isinstance(m, dict) else None, error={"code": -32600, "message": f"invalid request: {e}"})
# stdin closed: the client is gone, so stop the runs nobody will read
log("stop", stopped_runs=len(calls))
for id_ in list(calls):
    cancel(id_)
