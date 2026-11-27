// Tern -> OpenCode live link (auto-loaded from ~/.config/opencode/plugin/).
// Runs at every OpenCode start and reads Tern's own files, so new skills, agents, commands,
// MCP servers and rule edits in Tern show up in the next OpenCode session with no sync step.
// A file that can't be read or parsed is skipped and logged; everything else still loads.
import { appendFileSync, existsSync, mkdirSync, readdirSync, readFileSync } from "node:fs"
import { homedir } from "node:os"
import { basename, dirname, join } from "node:path"

const OMP = join(homedir(), ".omp", "agent")
const SERVER = join(homedir(), "TernMCP", "server.py")
// one JSON line per event, shared with TernMCP/server.py and opencode-link.js; `python ~/TernMCP/doctor.py` reads it
const LOG = process.env.TERN_LINK_LOG || join(homedir(), "TernMCP", "logs", "tern-link.jsonl")

function log(event, data, level = "info") {
  try {
    // local time, the same shape server.py writes
    const t = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 19).replace("T", " ")
    mkdirSync(dirname(LOG), { recursive: true })
    appendFileSync(LOG, JSON.stringify({ t, src: "plugin", pid: process.pid, level, event, ...data }) + "\n")
  } catch {} // logging must never break OpenCode's start
}

// `---` frontmatter -> {meta, body}; handles `key: value` and folded `key: >` blocks
function md(file) {
  const text = readFileSync(file, "utf8").replace(/^\uFEFF/, "").replace(/\r\n/g, "\n")
  const m = text.match(/^---\n([\s\S]*?)\n---\n?/)
  const meta = {}
  let key
  for (const line of m ? m[1].split("\n") : []) {
    const kv = line.match(/^([\w-]+):\s*(.*)$/)
    if (kv) meta[(key = kv[1])] = /^[>|]-?$/.test(kv[2]) ? "" : kv[2].replace(/^["']|["']$/g, "")
    else if (key && /^\s/.test(line)) meta[key] = `${meta[key]} ${line.trim()}`.trim()
  }
  return { meta, body: m ? text.slice(m[0].length) : text }
}
const mdFiles = (dir) => (existsSync(dir) ? readdirSync(dir).filter((f) => f.endsWith(".md")).map((f) => join(dir, f)) : [])
const json = (file) => (existsSync(file) ? JSON.parse(readFileSync(file, "utf8").replace(/^\uFEFF/, "")) : {})
const uniq = (...lists) => [...new Set(lists.flat())]
// one broken file must not cost OpenCode the rest of Tern's setup (TernMCP, permissions, snapshot off)
function each(files, fn) {
  for (const file of files) {
    try {
      fn(file)
    } catch (e) {
      log("config_error", { file, error: String(e?.message ?? e) }, "error")
    }
  }
}

export const TernLink = async ({ directory }) => ({
  config: async (cfg) => {
    // Tern's global rules and ponytail mode stay in context, as they do in Tern
    cfg.instructions = uniq(cfg.instructions ?? [], [join(OMP, "RULES.md"), join(OMP, "skills", "ponytail", "SKILL.md")].filter(existsSync))
    // OpenCode scans these for **/SKILL.md itself
    const skillDirs = [join(OMP, "skills"), join(OMP, "managed-skills"), join(directory, ".omp", "skills")].filter(existsSync)
    cfg.skills = { ...cfg.skills, paths: uniq(cfg.skills?.paths ?? [], skillDirs) }

    cfg.command ??= {}
    each(mdFiles(join(OMP, "commands")), (f) => {
      const { meta, body } = md(f)
      cfg.command[basename(f, ".md")] ??= { template: body, description: meta.description || body.trim().split("\n")[0].slice(0, 120) }
    })

    // Tern agents -> OpenCode subagents. omp model roles (`@critic`) don't exist here: the session model runs them.
    cfg.agent ??= {}
    each(mdFiles(join(OMP, "agents")), (f) => {
      const { meta, body } = md(f)
      if (!meta.description) return
      const tools = meta.tools?.split(",").map((t) => t.trim())
      const can = (...t) => !tools || t.some((x) => tools.includes(x))
      cfg.agent[meta.name || basename(f, ".md")] ??= {
        description: meta.description,
        mode: "subagent",
        prompt: body,
        permission: { edit: can("edit", "write") ? "allow" : "deny", bash: can("bash") ? "allow" : "deny" },
      }
    })

    // Tern's MCP servers (global + this project), minus the ones Tern disabled
    cfg.mcp ??= {}
    each([join(OMP, "mcp.json"), join(directory, ".omp", "mcp.json"), join(directory, ".mcp.json")], (file) => {
      const conf = json(file)
      for (const [name, s] of Object.entries(conf.mcpServers ?? {})) {
        if (conf.disabledServers?.includes(name) || s.disabled) continue
        cfg.mcp[name] ??= s.url
          ? { type: "remote", url: s.url, ...(s.headers && { headers: s.headers }) }
          : { type: "local", command: [s.command, ...(s.args ?? [])], ...(s.env && { environment: s.env }) }
      }
    })
    // Tern itself as a full agent (memory, bash, edit, eval, subagents): max $0.25 per call, one call at a time
    cfg.mcp.TernMCP ??= {
      type: "local",
      command: ["python", SERVER, "--max-cost", "0.25"],
      environment: { TERN_MCP_TIMEOUT: "580" },
      timeout: 600000,
    }
    // each call asks first; "always" in the prompt keeps it quiet for the rest of the session
    cfg.permission = { ...cfg.permission, TernMCP_ask: cfg.permission?.TernMCP_ask ?? "ask" }
    // OpenCode git-snapshots the whole cwd before and after every step (undo/revert); in a big folder such as
    // Temp (where Tern runs) that took 2+ minutes per message. Work goes through Tern, so skip it.
    cfg.snapshot ??= false
    log("config", {
      dir: directory,
      commands: Object.keys(cfg.command).length,
      agents: Object.keys(cfg.agent).length,
      mcp: Object.keys(cfg.mcp),
      ternmcp: cfg.mcp.TernMCP.command?.join(" "),
      snapshot: cfg.snapshot,
    })
  },
})
