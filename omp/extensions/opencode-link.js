// Tern <-> OpenCode link.
// 1. Autostart: an interactive Tern session starts `opencode serve` on 127.0.0.1:6274 (web chat; OpenCode
//    spawns TernMCP and Tern's MCP servers through ~/.config/opencode/plugin/tern.js).
// 2. Provider `tern-mcp`: pick e.g. `tern-mcp/big-pickle` in Tern and each message goes to that
//    OpenCode model through OpenCode's own server API (real OpenCode client, no spoofed headers). OpenCode
//    then works through Tern via the TernMCP_ask tool.
//    Problems (quota, auth, API errors, OpenCode retrying, permission prompts, questions) end the turn with a
//    ⚠ line in the chat instead of an omp error, so omp's retry/model fallback never re-sends the message
//    or switches to another model on its own.
// 3. Log: every turn (timing, tokens, ⚠ lines, failures) is one JSON line in ~/TernMCP/logs/tern-link.jsonl,
//    shared with TernMCP/server.py and plugin/tern.js. `python ~/TernMCP/doctor.py` reads it and checks the
//    live pieces.
import { AssistantMessageEventStream } from "@oh-my-pi/pi-ai";
import { spawn } from "node:child_process";
import { appendFileSync, mkdirSync, renameSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";

const PORT = Number(process.env.OPENCODE_LINK_PORT) || 6274; // tests point this at a fake OpenCode server
const BASE = `http://127.0.0.1:${PORT}`;
const API = "opencode-link-api";
const LOG = process.env.TERN_LINK_LOG || join(homedir(), "TernMCP", "logs", "tern-link.jsonl"); // tests: a temp file
// print runs (TernMCP's own omp calls, scripts) must never start the server
const PRINT = process.argv.some(arg => arg === "-p" || arg === "--print");
const SYSTEM =
	"Messages come from the user's Tern (omp) chat. Tern is the coding agent on this machine with long-term memory, " +
	"skills and tools: do code, file, memory and project work through the TernMCP_ask tool, and pass its session ID " +
	"back for follow-ups.";
const sessions = new Map(); // omp session id -> { id, dir } of its OpenCode session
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

// same shape as OpenCode's own ascending ids (it sorts messages by id): 48-bit (ms * 4096 + counter) hex, 14 base62
let idTime = 0;
let idCount = 0;
function messageId() {
	const now = Date.now();
	idCount = now === idTime ? idCount + 1 : 1;
	idTime = now;
	const hex = ((BigInt(now) * 4096n + BigInt(idCount)) & 0xffffffffffffn).toString(16).padStart(12, "0");
	const abc = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz";
	let tail = "";
	for (let i = 0; i < 14; i++) tail += abc[Math.floor(Math.random() * 62)];
	return `msg_${hex}${tail}`;
}

async function* sse(res) {
	const decoder = new TextDecoder();
	let buf = "";
	for await (const chunk of res.body) {
		buf += decoder.decode(chunk, { stream: true });
		let cut;
		while ((cut = buf.indexOf("\n\n")) >= 0) {
			const data = buf
				.slice(0, cut)
				.split("\n")
				.filter(line => line.startsWith("data:"))
				.map(line => line.slice(5).trim())
				.join("");
			buf = buf.slice(cut + 2);
			if (data) yield JSON.parse(data);
		}
	}
}

async function up() {
	try {
		return (await fetch(`${BASE}/global/health`, { signal: AbortSignal.timeout(1000) })).ok;
	} catch {
		return false;
	}
}

function startServer() {
	// WMI creates the process outside omp's process tree/job, so it outlives this session; ShowWindow 0 hides it
	const script =
		"$si = New-CimInstance -Namespace root/cimv2 -ClassName Win32_ProcessStartup -Property @{ShowWindow=[uint16]0} -ClientOnly; " +
		`Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine='cmd.exe /c opencode serve --port ${PORT} --hostname 127.0.0.1'; ` +
		`CurrentDirectory='${homedir()}'; ProcessStartupInformation=$si} | Out-Null`;
	spawn("powershell", ["-NoProfile", "-Command", script], { stdio: "ignore", windowsHide: true });
}

let starting;
async function ensureServer() {
	if (await up()) return true;
	if (PRINT) return false;
	starting ??= (async () => {
		const t0 = Date.now();
		startServer();
		for (let i = 0; i < 24; i++) {
			await sleep(500);
			if (await up()) {
				log("autostart", { ok: true, ms: Date.now() - t0 });
				return true;
			}
		}
		log("autostart", { ok: false, ms: Date.now() - t0 }, "error");
		return false;
	})().finally(() => {
		starting = undefined;
	});
	return starting;
}

// OpenCode answers these in milliseconds; the limit keeps a hung server from hanging the turn (Esc can't reach them)
const QUICK = () => AbortSignal.timeout(60000);

async function oc(path, dir, body) {
	const url = `${BASE}${path}?directory=${encodeURIComponent(dir)}`;
	const init =
		body === undefined
			? {}
			: { method: "POST", headers: { "content-type": "application/json" }, body: body && JSON.stringify(body) };
	const res = await fetch(url, { ...init, signal: QUICK() });
	const raw = await res.text();
	if (!res.ok) throw new Error(`${path}: HTTP ${res.status} ${raw.slice(0, 300)}`);
	return raw ? JSON.parse(raw) : null;
}

async function zenModels() {
	const { providers } = await (await fetch(`${BASE}/config/providers`, { signal: QUICK() })).json();
	return providers.find(p => p.id === "9router")?.models ?? {};
}

const cleanId = id => id.replace(/^ocz?\//, "");
function resolveModelId(id, models) {
	if (models?.[id]) return id;
	if (models?.[`oc/${id}`]) return `oc/${id}`;
	if (models?.[`ocz/${id}`]) return `ocz/${id}`;
	return id;
}

const textOf = content =>
	typeof content === "string"
		? content
		: (content ?? [])
				.filter(part => part.type === "text")
				.map(part => part.text)
				.join("\n");

const oneLine = (text, max) => text.replace(/\s+/g, " ").trim().slice(0, max);

function promptFor(messages, fresh) {
	let i = messages.length;
	while (i > 0 && messages[i - 1].role === "user") i--;
	const now = messages
		.slice(i)
		.map(m => textOf(m.content))
		.join("\n\n");
	if (!fresh || i === 0) return now;
	// ponytail: a new OpenCode session (Tern restart, switching from another model) gets the earlier chat as
	// plain text capped at 20k chars; turns other models answer later in the same session are not forwarded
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

// "N dk sonra (HH:MM)" / "S sa N dk sonra (HH:MM)" for a future epoch ms
const later = at => {
	const min = Math.ceil((at - Date.now()) / 60000);
	const span = min < 60 ? `${min} dk` : `${Math.floor(min / 60)} sa${min % 60 ? ` ${min % 60} dk` : ""}`;
	return `${span} sonra (${new Date(at).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" })})`;
};

function describe(error) {
	if (!error) return "bilinmeyen hata";
	const data = error.data ?? {};
	const raw = `${data.message ?? ""} ${data.responseBody ?? ""}`.trim();
	const quota = data.statusCode === 429 || /quota|rate.?limit|usage.?limit|FreeUsage|insufficient|credit/i.test(raw);
	const status = data.statusCode ? ` (HTTP ${data.statusCode})` : "";
	return `${quota ? "kota/limit doldu" : (error.name ?? "hata")}${status}: ${(raw || JSON.stringify(error)).slice(0, 500)}`;
}

// omp content blocks for one reply: OpenCode text -> "text", reasoning -> "thinking". Writing the other kind
// closes the open block and starts a new one.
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
	// true while a non-empty block of this kind is open, i.e. the next piece needs a separator
	const open = type => block?.type === type && block[type] !== "";
	return { emit, open, close };
}

// one OpenCode session per Tern session and directory
async function sessionFor(key, dir, messages) {
	const known = sessions.get(key);
	if (known?.dir === dir) return { sid: known.id, fresh: false };
	// titled after the first message so the OpenCode web list is readable (a set title also skips OpenCode's own
	// title-generation request)
	const asked = textOf(messages.findLast(m => m.role === "user")?.content);
	const first = oneLine(asked.replace(/<system-reminder>[\s\S]*?<\/system-reminder>/g, ""), 60);
	// the user started this from Tern, so TernMCP calls in this session need no extra approval, and files outside
	// the cwd are as open as they are to Tern itself (Tern can't show OpenCode's approval prompt, so these were
	// rejected; Tern usually runs in Temp). .env reads and doom_loop still ask, i.e. get rejected.
	const created = await oc("/session", dir, {
		title: first ? `Tern: ${first}` : "Tern",
		permission: [
			{ permission: "TernMCP_ask", pattern: "*", action: "allow" },
			{ permission: "external_directory", pattern: "*", action: "allow" },
		],
	});
	sessions.set(key, { id: created.id, dir });
	return { sid: created.id, fresh: true };
}

async function run(stream, model, context, options) {
	const zero = { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 };
	const out = {
		role: "assistant",
		content: [],
		api: API,
		provider: model.provider,
		model: model.id,
		usage: { ...zero, totalTokens: 0, cost: { ...zero, total: 0 } },
		stopReason: "stop",
		timestamp: Date.now(),
	};
	stream.push({ type: "start", partial: out });
	const { emit, open, close } = writer(stream, out);
	const say = text => emit("text", text);
	const gap = () => (open("text") ? "\n\n" : "");
	const warnings = []; // every ⚠ line of this turn, for the log
	const warn = text => {
		warnings.push(text.slice(0, 300));
		say(`${gap()}⚠ OpenCode (${model.id}) ${text}`);
	};

	const events = new AbortController();
	const signal = options?.signal;
	const onAbort = () => events.abort();
	signal?.addEventListener("abort", onAbort, { once: true });
	if (signal?.aborted) events.abort(); // aborted before we got here: the listener would never fire
	const dir = options?.cwd ?? process.cwd();
	const key = options?.sessionId ?? "default";
	const t0 = Date.now();
	let sid, fresh, mine, variant, sentAt, firstAt, failure;
	let tools = 0;
	let reason = "stop";
	try {
		if (!(await ensureServer())) {
			warn(`sunucusu ${BASE} adresinde çalışmıyor ve açılamadı.`);
			return;
		}
		({ sid, fresh } = await sessionFor(key, dir, context.messages));
		const feed = sse(await fetch(`${BASE}/event?directory=${encodeURIComponent(dir)}`, { signal: events.signal }));
		// after Esc OpenCode stops only once a running tool (e.g. a long TernMCP_ask) returns; wait for that older
		// run to end first so this message is not queued behind it
		if ((await oc("/session/status", dir))?.[sid]) {
			say("⏳ Önceki OpenCode işi hâlâ bitiyor (çalışan araç bitmeden duramıyor); bitince mesajın gönderilecek.");
			for (let r; !(r = await feed.next()).done; ) {
				if (r.value.type === "session.idle" && r.value.properties?.sessionID === sid) break;
			}
		}
		// Tern's thinking level, already clamped by omp to the model's variants. off: a model's "none" variant
		// if it has one (OpenCode's Default still thinks there), else Default
		const zm = await zenModels().catch(() => ({}));
		const modelID = resolveModelId(model.id, zm);
		variant =
			options?.reasoning ??
			(options?.disableReasoning && zm[modelID]?.variants?.none ? "none" : undefined);
		const text = promptFor(context.messages, fresh);
		mine = messageId();
		sentAt = Date.now();
		await oc(`/session/${sid}/prompt_async`, dir, {
			messageID: mine,
			model: { providerID: "9router", modelID },
			system: SYSTEM,
			variant,
			parts: [{ type: "text", text }],
		});
		// a "sent" with no "turn" after it = the turn hung or Tern was closed mid-answer
		log("sent", { id: mine, omp: key, oc: sid, model: model.id, variant, dir, fresh, chars: text.length });

		const roles = new Map(); // messageID -> role
		const kinds = new Map(); // partID -> part type
		const shown = new Map(); // text/reasoning partID -> text shown so far
		const toolsSeen = new Set();
		const infos = new Map(); // our assistant messages (one per step) -> latest info
		const spans = new Map(); // assistant messageID -> [first, last] output time, for token/s
		const reasoned = new Set(); // assistant messages whose reasoning was streamed (not just billed)
		let started = false; // our message is stored; idle/error events before that belong to an older run
		// text parts stream as the reply, reasoning parts as thinking
		const show = (id, mid, kind, full) => {
			const prev = shown.get(id) ?? "";
			if (full.length <= prev.length) return;
			const now = Date.now();
			firstAt ??= now;
			const span = spans.get(mid);
			if (span) span[1] = now;
			else spans.set(mid, [now, now]);
			const type = kind === "text" ? "text" : "thinking";
			if (type === "thinking") reasoned.add(mid);
			if (!shown.has(id) && open(type)) emit(type, "\n\n");
			shown.set(id, full);
			emit(type, full.slice(prev.length));
		};
		// returns true when the turn is over
		const handle = async ev => {
			const p = ev.properties ?? {};
			if (p.sessionID !== sid) return false;
			if (ev.type === "message.updated") {
				const ours = p.info.id === mine || (p.info.role === "assistant" && p.info.parentID === mine);
				started ||= ours;
				roles.set(p.info.id, ours ? p.info.role : "other");
				if (ours && p.info.role === "assistant") infos.set(p.info.id, p.info);
				return false;
			}
			if (!started) return false;
			switch (ev.type) {
				case "message.part.updated": {
					const part = p.part;
					kinds.set(part.id, part.type);
					if (roles.get(part.messageID) !== "assistant") return false;
					if (part.type === "text" || part.type === "reasoning") show(part.id, part.messageID, part.type, part.text ?? "");
					if (part.type === "tool") {
						const { status, error, input, time } = part.state ?? {};
						if (status === "running" && !toolsSeen.has(part.id)) {
							toolsSeen.add(part.id);
							tools++;
							// what the tool works on: TernMCP_ask prompt, bash command, file path... (known keys first: a
							// follow-up TernMCP_ask may list its session id or cwd before the prompt)
							const { prompt, command, filePath, pattern, url } = input ?? {};
							const named = [prompt, command, filePath, pattern, url].find(v => typeof v === "string");
							const what = oneLine(named ?? Object.values(input ?? {}).find(v => typeof v === "string") ?? "", 80);
							say(`${gap()}🔧 ${part.tool}${what ? `: ${what}` : ""}…`);
						}
						// slow tools (a TernMCP_ask runs a whole Tern turn) say when they are done and how long they took
						const secs = (time?.end - time?.start) / 1000;
						if (status === "completed" && toolsSeen.delete(part.id) && secs >= 5) say(`${gap()}✓ ${part.tool} ${secs.toFixed(1)} sn`);
						if (status === "error") warn(`aracı ${part.tool} hata verdi: ${String(error).slice(0, 300)}`);
					}
					return false;
				}
				case "message.part.delta": {
					const kind = kinds.get(p.partID);
					if (p.field === "text" && (kind === "text" || kind === "reasoning") && roles.get(p.messageID) === "assistant") {
						show(p.partID, p.messageID, kind, (shown.get(p.partID) ?? "") + p.delta);
					}
					return false;
				}
				case "session.status": {
					if (p.status?.type !== "retry") return false;
					// OpenCode would keep re-sending to the failing model; stop it and tell the user instead
					await oc(`/session/${sid}/abort`, dir, null).catch(() => {});
					// Zen shows no remaining free quota. A spent limit (FreeUsageLimitError is a 429) arrives here as
					// OpenCode's first retry; its delay is the 429's retry-after when Zen sends one, else backoff of
					// at most 2.5 s on attempt 1 (OpenCode 1.19.5), so a minute or more away means "reopens then"
					const wait = p.status.next - Date.now() >= 60000 ? ` · OpenCode ${later(p.status.next)} tekrar deneyecekti` : "";
					warn(`hata verdi ve yeniden denemeye geçti; durdurdum, tekrar istek gönderilmedi. Sebep: ${p.status.message}${wait}`);
					return true;
				}
				case "session.error":
					if (p.error?.name === "MessageAbortedError" && signal?.aborted) return true;
					warn(describe(p.error));
					return true;
				case "permission.asked":
					await oc(`/permission/${p.id}/reply`, dir, { reply: "reject" }).catch(() => {});
					warn(
						`"${p.permission}" izni istedi (${(p.patterns ?? []).join(", ")}); Tern'den onaylanamadığı için reddedildi. ` +
							`Bu iş için Tern'i (TernMCP) kullanmasını iste ya da işi ${BASE} web arayüzünde yap.`,
					);
					return false;
				case "question.asked":
					await oc(`/question/${p.id}/reject`, dir, null).catch(() => {});
					warn(
						`soru sordu, cevabını bir sonraki mesajında yaz:\n${(p.questions ?? []).map(q => `- ${q.question ?? q.header ?? JSON.stringify(q)}`).join("\n")}`,
					);
					return false;
				case "session.idle":
					return true;
				default:
					return false;
			}
		};

		let ended = false;
		for await (const ev of feed) if ((ended = await handle(ev))) break;
		// OpenCode keeps this stream open for as long as it runs, so a clean close means the server went away
		if (!ended) warn("ile bağlantı cevap bitmeden kapandı (sunucu kapandı ya da yeniden başladı); cevap eksik olabilir.");
		for (const { tokens: t = {}, cost = 0 } of infos.values()) {
			out.usage.input += t.input ?? 0;
			out.usage.output += (t.output ?? 0) + (t.reasoning ?? 0);
			out.usage.cacheRead += t.cache?.read ?? 0;
			out.usage.cacheWrite += t.cache?.write ?? 0;
			out.usage.cost.total += cost;
		}
		out.usage.totalTokens = out.usage.input + out.usage.output + out.usage.cacheRead + out.usage.cacheWrite;
		if (!out.content.some(c => c.type === "text")) warn("boş cevap döndü.");
		if (firstAt) {
			// generation speed: tokens over the time OpenCode was streaming them (tool runs between steps excluded);
			// reasoning tokens count only when that reasoning streamed, hidden thinking falls into "ilk token"
			const secs = [...spans.values()].reduce((sum, [a, b]) => sum + b - a, 0) / 1000;
			let streamed = 0;
			for (const [id, { tokens: t = {} }] of infos) streamed += (t.output ?? 0) + (reasoned.has(id) ? (t.reasoning ?? 0) : 0);
			const stats = [`ilk token ${((firstAt - sentAt) / 1000).toFixed(1)} sn`];
			if (streamed && secs >= 0.2) stats.unshift(`${(streamed / secs).toFixed(1)} token/sn (${out.usage.output} token)`);
			say(`\n\n⚡ ${stats.join(" · ")}`);
			// what omp's model picker measures its t/s column from (output tokens / duration, like its own providers'
			// per-request time); tool runs between steps stay out. ponytail: later steps' wait before their first
			// token is not counted, so multi-step turns read slightly fast
			out.ttft = firstAt - sentAt;
			out.duration = out.ttft + secs * 1000;
		}
	} catch (error) {
		if (signal?.aborted) {
			reason = "aborted";
			if (sid) await oc(`/session/${sid}/abort`, dir, null).catch(() => {});
		} else {
			failure = error;
			warn(`bağlantı hatası: ${error?.message ?? error}`);
		}
	} finally {
		events.abort();
		signal?.removeEventListener("abort", onAbort);
		close();
		out.stopReason = reason;
		log(
			"turn",
			{
				id: mine,
				omp: key,
				oc: sid,
				model: model.id,
				dir,
				variant,
				stop: reason,
				ms: Date.now() - t0,
				first_ms: firstAt && firstAt - sentAt,
				input: out.usage.input,
				output: out.usage.output,
				cache: out.usage.cacheRead,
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

// OpenCode's effort variants (its Default/Low/High/Max picker) as omp thinking levels; omp clamps the chosen
// level to these and passes it as options.reasoning
const EFFORTS = ["minimal", "low", "medium", "high", "xhigh", "max"];
// 9router free lanes: oc/<model> (free pool) and ocz/<model>-free (Zen account lane)
const FREE = /^ocz?\/(big-pickle|.+-free)$|^free-chain$/;
// Tern's model picker badges each row with the provider id's initials ("tern-mcp" -> TM; Tern has no custom
// provider logos); the name shows under the list and in the status line
const row = (id, name, contextWindow, maxTokens, efforts = []) => ({
	id,
	name: `🌉 TernMCP-${name}`,
	reasoning: efforts.length > 0,
	...(efforts.length && { thinking: { mode: "effort", efforts } }),
	input: ["text"],
	cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
	contextWindow: contextWindow || 200000, // OpenCode reports limit 0 for 9router rows; omp drops 0-context rows
	maxTokens: maxTokens || 32000,
});

export default function (pi) {
	pi.registerProvider("tern-mcp", {
		baseUrl: `${BASE}/`, // unused: the stream below talks to OpenCode itself
		apiKey: "unused",
		api: API,
		streamSimple(model, context, options) {
			const stream = new AssistantMessageEventStream();
			void run(stream, model, context, options);
			return stream;
		},
		// used until the live list below loads
		models: [row("big-pickle", "big-pickle", 200000, 32000)],
		// only OpenCode's 9router models that are free (what ~/.config/opencode/opencode.json lists); omp caches this for 24 h
		async fetchDynamicModels() {
			try {
				if (!(await ensureServer())) throw new Error(`OpenCode server not running on ${BASE}`);
				const byBase = new Map();
				for (const m of Object.values(await zenModels())) {
					if (m.status !== "active" || m.cost?.input || m.cost?.output || !FREE.test(m.id)) continue;
					const base = cleanId(m.id);
					const prev = byBase.get(base);
					// deduplicate oc/ vs ocz/: always prefer oc/ (footer-shim auto-falls back to ocz/ on 429/502/503)
					if (!prev || (m.id.startsWith("oc/") && !prev.id.startsWith("oc/"))) byBase.set(base, m);
				}
				const rows = [...byBase.entries()]
					.sort(([a], [b]) => (a === "free-chain" ? -1 : b === "free-chain" ? 1 : a.localeCompare(b)))
					.map(([base, m]) => row(base, cleanId(m.name || base), m.limit?.context, m.limit?.output, EFFORTS.filter(e => m.variants?.[e])));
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
		await ensureServer();
	});
}
