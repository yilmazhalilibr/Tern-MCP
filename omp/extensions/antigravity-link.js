// Antigravity <-> Tern link.
// 1. Provider `antigravity`: pick e.g. `antigravity/gemini-4-hydrogen-xhigh` in Tern and each message goes to
//    that model through the Antigravity language server's local HTTP API (the same one the Antigravity app's
//    Hub UI uses). The agent runs as an Antigravity "conversation" (Cascade): one conversation per Tern
//    session and directory, first turn creates it with the prompt, later turns append via SendUserCascadeMessage.
// 2. Autostart: if no Antigravity language server is listening (app closed), a headless one is started via WMI
//    so it outlives this session; its discovery file lands in ~/.gemini/antigravity/daemon/hub_<port>.json.
// 3. Log: every turn (timing, tokens, ⚠ lines, failures) is one JSON line in ~/TernMCP/logs/tern-link.jsonl,
//    shared with TernMCP/server.py and plugin/tern.js. `python ~/TernMCP/doctor.py` reads it.
import { AssistantMessageEventStream } from "@oh-my-pi/pi-ai";
import { spawn } from "node:child_process";
import { appendFileSync, existsSync, mkdirSync, readFileSync, readdirSync, renameSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";

const API = "antigravity-link-api";
const LOG = process.env.TERN_LINK_LOG || join(homedir(), "TernMCP", "logs", "tern-link.jsonl"); // tests: a temp file
const GEMINI_DIR = join(homedir(), ".gemini");
const AGY_DIR = join(GEMINI_DIR, "antigravity");
const DAEMON_DIR = join(AGY_DIR, "daemon");
const LSS = "exa.language_server_pb.LanguageServerService";
const CONV = "product.v1.ConversationService";
// metadata only; a stale value changes nothing about the API. Override when Antigravity updates.
const IDE_VERSION = process.env.ANTIGRAVITY_IDE_VERSION || "2.39.0";
// tests point this at a fake language server; empty = discover via the daemon dir / autostart
const LS_BASE_OVERRIDE = process.env.ANTIGRAVITY_LINK_BASE || "";
// true for one-shot `omp -p` runs (TernMCP's server.py/doctor.py, scripts); they skip the session_start pre-warm
const PRINT = process.argv.some(arg => arg === "-p" || arg === "--print");
const sessions = new Map(); // omp session id -> { id, dir, emitted } of its Antigravity conversation
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

try {
	mkdirSync(dirname(LOG), { recursive: true });
	if (statSync(LOG).size > 5_000_000) renameSync(LOG, `${LOG}.1`); // keep one old file
} catch {}

function log(event, data = {}, level = "info") {
	try {
		// local time, the same shape server.py writes
		const t = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 19).replace("T", " ");
		appendFileSync(LOG, `${JSON.stringify({ t, src: "link", pid: process.pid, level, event, ...data })}\n`);
	} catch {} // logging must never break a turn
}

const textOf = content =>
	typeof content === "string"
		? content
		: (content ?? [])
				.filter(part => part.type === "text")
				.map(part => part.text)
				.join("\n");

const oneLine = (text, max) => text.replace(/\s+/g, " ").trim().slice(0, max);

// trailing user messages of this turn; on a fresh conversation the earlier Tern chat rides along as plain text
function promptFor(messages, fresh) {
	let i = messages.length;
	while (i > 0 && messages[i - 1].role === "user") i--;
	const now = messages
		.slice(i)
		.map(m => textOf(m.content))
		.join("\n\n");
	if (!fresh || i === 0) return now;
	const past = messages
		.slice(0, i)
		.filter(m => m.role === "user" || m.role === "assistant")
		.map(m => [m.role === "user" ? "User" : "Assistant", textOf(m.content).replace(/\n*⚡ [^\n]*$/, "").trim()])
		.filter(([, text]) => text)
		.map(([who, text]) => `${who}: ${text}`)
		.join("\n\n")
		.slice(-20000);
	return past ? `Earlier conversation in Tern:\n\n${past}\n\n---\n\n${now}` : now;
}

// ---------------------------------------------------------------------------
// Language server: discovery (the app's or an earlier one) or headless start
// ---------------------------------------------------------------------------

async function probeLs(base, csrf) {
	try {
		const r = await fetch(`${base}/${LSS}/GetAuthStatus`, {
			method: "POST",
			headers: { "content-type": "application/json", "x-codeium-csrf-token": csrf },
			body: "{}",
			signal: AbortSignal.timeout(2500),
		});
		return r.ok ? { base, csrf } : null;
	} catch {
		return null;
	}
}

function findLsBin() {
	try {
		// agentapi.bat ships the exact binary path of this install
		const bat = readFileSync(join(AGY_DIR, "bin", "agentapi.bat"), "utf8");
		const m = bat.match(/"([^"]*language_server\.exe)"/);
		if (m && existsSync(m[1])) return m[1];
	} catch {}
	const local = process.env.LOCALAPPDATA;
	if (local) {
		const def = join(local, "Programs", "antigravity", "resources", "bin", "language_server.exe");
		if (existsSync(def)) return def;
	}
	return null;
}

function startLs(bin, csrf) {
	// WMI creates the process outside omp's process tree/job, so it outlives this session; ShowWindow 0 hides it
	const inner =
		`set ANTIGRAVITY_SERVER_CSRF_TOKEN=${csrf}&& "${bin}" --standalone --override_ide_name antigravity ` +
		`--subclient_type hub --override_ide_version ${IDE_VERSION} --override_user_agent_name antigravity ` +
		`--https_server_port 0 --http_server_port 0 --app_data_dir antigravity ` +
		`--api_server_url https://generativelanguage.googleapis.com ` +
		`--cloud_code_endpoint https://daily-cloudcode-pa.googleapis.com --enable_sidecars`;
	const script =
		`$si = New-CimInstance -Namespace root/cimv2 -ClassName Win32_ProcessStartup -Property @{ShowWindow=[uint16]0} -ClientOnly; ` +
		`Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine='cmd.exe /c ${inner}'; ` +
		`CurrentDirectory='${homedir()}'; ProcessStartupInformation=$si} | Out-Null`;
	spawn("powershell", ["-NoProfile", "-Command", script], { stdio: "ignore", windowsHide: true });
}

// newest hub_*.json whose port answers; the LS writes its discovery file at startup
async function scanDaemon() {
	let best = null;
	let bestMtime = -1;
	let files = [];
	try {
		files = readdirSync(DAEMON_DIR);
	} catch {
		return null;
	}
	for (const f of files) {
		if (!/^hub_\d+\.json$/.test(f)) continue;
		let h;
		try {
			h = JSON.parse(readFileSync(join(DAEMON_DIR, f), "utf8"));
		} catch {
			continue;
		}
		if (!h.httpPort) continue;
		const p = await probeLs(`http://127.0.0.1:${h.httpPort}`, h.csrfToken || "");
		if (p) {
			let mt = 0;
			try {
				mt = statSync(join(DAEMON_DIR, f)).mtimeMs;
			} catch {}
			if (mt >= bestMtime) {
				bestMtime = mt;
				best = p;
			}
		}
	}
	return best;
}

let lsCache = null;

async function ensureLs() {
	if (LS_BASE_OVERRIDE) return { base: LS_BASE_OVERRIDE, csrf: process.env.ANTIGRAVITY_LINK_CSRF || "ompls-test" };
	if (lsCache) {
		const p = await probeLs(lsCache.base, lsCache.csrf);
		if (p) return p;
		lsCache = null;
	}
	const found = await scanDaemon();
	if (found) {
		lsCache = found;
		return found;
	}
	const bin = findLsBin();
	if (!bin) {
		log("ls", { found: false, error: "language_server.exe not found" }, "error");
		return null;
	}
	const csrf = "ompls" + Math.random().toString(36).slice(2, 10);
	const t0 = Date.now();
	startLs(bin, csrf);
	for (let i = 0; i < 40; i++) {
		await sleep(500);
		const p = await scanDaemon();
		if (p) {
			lsCache = p;
			log("ls", { found: true, started: true, base: p.base, ms: Date.now() - t0 });
			return p;
		}
	}
	log("ls", { found: false, started: true, ms: Date.now() - t0 }, "error");
	return null;
}

async function agy(base, csrf, path, body) {
	const res = await fetch(`${base}/${path}`, {
		method: "POST",
		headers: { "content-type": "application/json", "x-codeium-csrf-token": csrf },
		body: JSON.stringify(body ?? {}),
		signal: AbortSignal.timeout(30000),
	});
	const raw = await res.text();
	if (!res.ok) throw new Error(`${path}: HTTP ${res.status} ${raw.slice(0, 300)}`);
	return raw ? JSON.parse(raw) : null;
}

// ---------------------------------------------------------------------------
// omp content blocks for one reply: text -> "text", reasoning -> "thinking"
// ---------------------------------------------------------------------------

function writer(stream, out) {
	let block; // the open block: { type: "text", text } or { type: "thinking", thinking }
	const close = () => {
		if (!block) return;
		stream.push({ type: `${block.type}_end`, contentIndex: out.content.length - 1, content: block[block.type], partial: out });
		block = undefined;
	};
	const emit = (type, delta) => {
		if (block?.type !== type) {
			close();
			block = { type, [type]: "" };
			out.content.push(block);
			stream.push({ type: `${type}_start`, contentIndex: out.content.length - 1, partial: out });
		}
		block[type] += delta;
		stream.push({ type: `${type}_delta`, contentIndex: out.content.length - 1, delta, partial: out });
	};
	const open = type => block?.type === type && block[type] !== "";
	return { emit, open, close };
}

// a finished Cascade step -> chat lines. Returns modelUsage to add to the turn's totals.
function emitStep(step, say, emit, open) {
	const usage = step.metadata?.modelUsage;
	const type = step.type ?? "";
	if (type === "CORTEX_STEP_TYPE_USER_INPUT") return null; // Tern already shows the user's message
	if (type === "CORTEX_STEP_TYPE_PLANNER_RESPONSE") {
		const pr = step.plannerResponse ?? {};
		const thinking = (pr.thinking ?? "").trim();
		const text = (pr.response ?? pr.modifiedResponse ?? "").trim();
		if (thinking) emit("thinking", `${open("thinking") ? "\n\n" : ""}${thinking}`);
		if (text) say(`${open("text") ? "\n\n" : ""}${text}`);
		return usage ?? null;
	}
	if (type === "CORTEX_STEP_TYPE_ERROR_MESSAGE") {
		say(`${open("text") ? "\n\n" : ""}⚠ adım hata verdi: ${oneLine(JSON.stringify(step.errorDetails ?? step.systemMessage ?? step), 300)}`);
		return usage ?? null;
	}
	// tool steps: we only see finished steps, so one 🔧 line on completion
	const detail =
		step.runCommand?.command ?? step.command ?? step.fileChange?.path ?? step.viewFile?.path ?? step.path ??
		step.mcpTool?.name ?? step.searchWeb?.query ?? "";
	const label = type.replace(/^CORTEX_STEP_TYPE_/, "").toLowerCase().replace(/_/g, " ");
	if (detail) say(`${open("text") ? "\n\n" : ""}🔧 ${label}: ${oneLine(String(detail), 80)}…`);
	else say(`${open("text") ? "\n\n" : ""}🔧 ${label}…`);
	return usage ?? null;
}

async function run(stream, model, context, options) {
	const out = {
		role: "assistant",
		content: [],
		api: API,
		provider: model.provider,
		model: model.id,
		usage: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, totalTokens: 0, cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 } },
		stopReason: "stop",
		timestamp: Date.now(),
	};
	stream.push({ type: "start", partial: out });
	const { emit, open, close } = writer(stream, out);
	const say = text => emit("text", text);
	const warnings = []; // every ⚠ line of this turn, for the log
	const warn = text => {
		warnings.push(text.slice(0, 300));
		say(`${open("text") ? "\n\n" : ""}⚠ Antigravity (${model.id}) ${text}`);
	};

	const signal = options?.signal;
	const dir = options?.cwd ?? process.cwd();
	const key = options?.sessionId ?? "default";
	const t0 = Date.now();
	let cid, fresh, sentAt, firstAt, failure;
	let reason = "stop";
	let tools = 0;
	try {
		const ls = await ensureLs();
		if (!ls) {
			warn("language server çalışmıyor ve başlatılamadı; Antigravity kurulu ve giriş yapılmış olmalı.");
			return;
		}
		const { base, csrf } = ls;
		const known = sessions.get(key);
		if (known && known.dir === dir) {
			cid = known.id;
			fresh = false;
		} else {
			const asked = textOf(context.messages.findLast(m => m.role === "user")?.content);
			const first = oneLine(asked.replace(/<system-reminder>[\s\S]*?<\/system-reminder>/g, ""), 60);
			const created = await agy(base, csrf, `${CONV}/CreateConversation`, {
				prompt: [{ text: promptFor(context.messages, true) }],
				model: model.id,
				title: first ? `Tern: ${first}` : "Tern",
			});
			cid = created.conversation.id;
			sessions.set(key, { id: cid, dir, emitted: 0 });
			fresh = true;
		}
		const sess = sessions.get(key);
		if (!fresh) {
			let i = context.messages.length;
			while (i > 0 && context.messages[i - 1].role === "user") i--;
			const now = context.messages
				.slice(i)
				.map(m => textOf(m.content))
				.join("\n\n");
			await agy(base, csrf, `${LSS}/SendUserCascadeMessage`, { cascadeId: cid, message: now });
		}
		sentAt = Date.now();
		log("sent", { omp: key, agy: cid, model: model.id, dir, fresh, chars: textOf(context.messages.findLast(m => m.role === "user")?.content).length });

		// the agent runs asynchronously: poll the step list, emit each finished step, stop when idle
		let emitted = sess.emitted ?? 0;
		const deadline = Date.now() + 280_000;
		let stable = 0;
		let sawAny = false;
		while (Date.now() < deadline) {
			if (signal?.aborted) {
				reason = "aborted";
				break;
			}
			let steps = [];
			let runState = "";
			try {
				const sr = await agy(base, csrf, `${LSS}/GetCascadeTrajectorySteps`, { cascadeId: cid });
				steps = sr.steps ?? [];
				const cr = await agy(base, csrf, `${CONV}/GetConversation`, { conversationId: cid });
				runState = cr.state?.runState ?? "";
			} catch (e) {
				if (!sawAny) {
					await sleep(400);
					continue;
				}
				warn(`adım listesi alınamadı: ${e?.message ?? e}`);
				break;
			}
			sawAny = true;
			for (let i = emitted; i < steps.length; i++) {
				const status = steps[i].status ?? "";
				if (!status.includes("DONE")) break; // this step is still generating/waiting; re-check next poll
				const u = emitStep(steps[i], say, emit, open);
				if (u) {
					out.usage.input += Number(u.inputTokens ?? 0);
					out.usage.output += Number(u.outputTokens ?? 0) + Number(u.thinkingOutputTokens ?? 0);
					out.usage.totalTokens += Number(u.inputTokens ?? 0) + Number(u.outputTokens ?? 0);
				}
				const stype = steps[i].type ?? "";
				if (stype.startsWith("CORTEX_STEP_TYPE_") && !stype.includes("PLANNER") && !stype.includes("USER_INPUT")) tools++;
				emitted = i + 1;
				firstAt ??= Date.now(); // first content of this turn arrived
			}
			sess.emitted = emitted;
			if (runState === "RUN_STATE_IDLE" && emitted >= steps.length && steps.length > 0) {
				if (++stable >= 2) break; // two consecutive idle-and-complete polls
			} else stable = 0;
			await sleep(400);
		}
		if (!sawAny) warn("cevap gelmeden süre doldu ya da adım listesi boş döndü.");
		else if (!out.content.some(c => c.type === "text")) warn("boş cevap döndü.");
		if (sentAt) {
			out.ttft = (firstAt ?? Date.now()) - sentAt;
			out.duration = Date.now() - t0;
			const secs = Math.max((Date.now() - sentAt) / 1000, 0.2);
			say(`\n\n⚡ ${(out.usage.output / secs).toFixed(1)} token/sn · ilk token ${(out.ttft / 1000).toFixed(1)} sn${tools ? ` · ${tools} araç` : ""}`);
		}
	} catch (error) {
		if (signal?.aborted) reason = "aborted";
		else {
			failure = error;
			warn(`bağlantı hatası: ${error?.message ?? error}`);
		}
	} finally {
		close();
		out.stopReason = reason;
		out.usage.totalTokens = out.usage.input + out.usage.output;
		log(
			"turn",
			{
				omp: key,
				agy: cid,
				model: model.id,
				dir,
				stop: reason,
				ms: Date.now() - t0,
				first_ms: firstAt && sentAt ? firstAt - sentAt : undefined,
				input: out.usage.input,
				output: out.usage.output,
				tools,
				warns: warnings.length ? warnings : undefined,
				error: failure && String(failure.stack ?? failure).slice(0, 800),
			},
			failure ? "error" : warnings.length ? "warn" : "info",
		);
		if (reason === "aborted") {
			out.errorMessage = "aborted";
			stream.push({ type: "error", reason, error: out });
		} else {
			stream.push({ type: "done", reason, message: out });
		}
		stream.end();
	}
}

const row = (id, name, contextWindow, maxTokens, reasoning) => ({
	id,
	name,
	reasoning: !!reasoning,
	input: ["text"],
	cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
	contextWindow: contextWindow || 200000, // omp drops 0-context rows
	maxTokens: maxTokens || 32000,
});

export default function (pi) {
	pi.registerProvider("antigravity", {
		baseUrl: "http://127.0.0.1:0/", // unused: the stream below discovers the language server port itself
		apiKey: "unused",
		api: API,
		streamSimple(model, context, options) {
			const stream = new AssistantMessageEventStream();
			void run(stream, model, context, options);
			return stream;
		},
		// used until the live list below loads
		models: [row("gemini-3-flash", "Gemini 3 Flash", 1048576, 65536, true)],
		async fetchDynamicModels() {
			try {
				const ls = await ensureLs();
				if (!ls) throw new Error("Antigravity language server not running");
				const resp = await agy(ls.base, ls.csrf, `${LSS}/GetAvailableModels`, {});
				const models = resp.response?.models ?? resp.models ?? {};
				const rows = Object.entries(models)
					.filter(([key]) => !key.startsWith("tab_")) // tab autocomplete models are not chat models
					.map(([key, m]) => row(key, m.displayName || key, m.maxTokens, m.maxOutputTokens, m.supportsThinking));
				log("models", { count: rows.length });
				return rows;
			} catch (error) {
				log("models", { error: String(error?.message ?? error) }, "error");
				throw error;
			}
		},
	});

	if (PRINT) return;
	pi.on("session_start", async () => {
		await ensureLs();
	});
}
