// Tern -> OpenCode live link (auto-loaded from ~/.config/opencode/plugin/).
// Runs at every OpenCode start and reads Tern's own files, so new skills, agents, commands,
// MCP servers and rule edits in Tern show up in the next OpenCode session with no sync step.
// A file that can't be read or parsed is skipped and logged; everything else still loads.
//
// Dual-shape entrypoint: V2 loaders call setup(ctx) and register domain transforms;
// V1-compat loaders (Desktop/TUI) call server() and expect the old `config` hook.
// Keep both bodies in sync when changing what Tern contributes.
import { appendFileSync, existsSync, mkdirSync, readdirSync, readFileSync } from "node:fs"
import { homedir } from "node:os"
import { basename, dirname, join } from "node:path"

const OMP = join(homedir(), ".omp", "agent")
const SERVER = join(homedir(), "TernMCP", "server.py")
// one JSON line per event, shared with TernMCP/server.py and opencode-link.js; `python ~/TernMCP/doctor.py` reads it
const LOG = process.env.TERN_LINK_LOG || join(homedir(), "TernMCP", "logs", "tern-link.jsonl")
const TERN_RULE = { action: "TernMCP_ask", resource: "*", effect: "ask" }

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
// one broken file must not cost OpenCode the rest of Tern's setup
function each(files, fn) {
  for (const file of files) {
    try {
      fn(file)
    } catch (e) {
      log("config_error", { file, error: String(e?.message ?? e) }, "error")
    }
  }
}
const skillId = (s) => s.toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "")
// replace same action+resource rule (rules apply last-match-wins, so ours go last)
const setRule = (rules, rule) => [...(rules ?? []).filter((r) => !(r.action === rule.action && r.resource === rule.resource)), rule]

async function ternSetup(ctx) {
  const directory = ctx.location.directory
  const reg = async (label, fn) => {
    try {
      await fn()
    } catch (e) {
      log("config_error", { file: label, error: String(e?.message ?? e) }, "error")
    }
  }

  // Tern's global rules and ponytail mode stay in context, as they do in Tern (V1: cfg.instructions)
  const instructionText = [join(OMP, "RULES.md"), join(OMP, "skills", "ponytail", "SKILL.md")]
    .filter(existsSync)
    .map((f) => {
      try {
        return readFileSync(f, "utf8")
      } catch {
        return ""
      }
    })
    .join("\n\n")
  if (instructionText.trim()) {
    await reg("instructions", () =>
      ctx.session.hook("context", (event) => {
        event.system.push({ type: "text", text: instructionText })
      }),
    )
  }

  // Tern skills -> OpenCode skills (V1: cfg.skills.paths scan dirs)
  const skills = []
  const seenSkillIds = new Set()
  const addSkill = (file, fallbackName) => {
    const { meta, body } = md(file)
    let id = skillId(meta.name || fallbackName)
    if (!id) return
    for (let n = 2; seenSkillIds.has(id); n++) id = `${skillId(fallbackName)}-${n}`
    seenSkillIds.add(id)
    skills.push({ id, name: meta.name || fallbackName, description: meta.description || "", path: file, content: body })
  }
  for (const dir of [join(OMP, "skills"), join(OMP, "managed-skills"), join(directory, ".omp", "skills")].filter(existsSync)) {
    each([join(dir, "SKILL.md")].filter(existsSync), (f) => addSkill(f, basename(dir)))
    let entries = []
    try {
      entries = readdirSync(dir, { withFileTypes: true }).filter((e) => e.isDirectory())
    } catch {}
    for (const e of entries) {
      const f = join(dir, e.name, "SKILL.md")
      if (existsSync(f)) each([f], (file) => addSkill(file, e.name))
    }
  }
  await reg("skills", () =>
    ctx.skill.transform((editor) => {
      for (const s of skills) editor.add(s)
    }),
  )

  // Tern commands -> OpenCode commands (V1: cfg.command templates)
  const commands = []
  each(mdFiles(join(OMP, "commands")), (f) => {
    const { meta, body } = md(f)
    const name = basename(f, ".md")
    if (!commands.some((c) => c.name === name)) {
      commands.push({
        name,
        description: meta.description || body.trim().split("\n")[0].slice(0, 120),
        template: body,
      })
    }
  })
  await reg("commands", () =>
    ctx.command.transform((editor) => {
      for (const c of commands) {
        editor.add({
          name: c.name,
          description: c.description,
          execute: async ({ sessionID, prompt, delivery }) => {
            const arg = (prompt?.text ?? "").trim()
            const text = c.template.includes("$ARGUMENTS")
              ? c.template.replaceAll("$ARGUMENTS", arg)
              : arg
                ? `${c.template.trimEnd()}\n\n${arg}`
                : c.template
            await ctx.session.prompt({
              ...prompt,
              sessionID,
              text,
              delivery,
            })
          },
        })
      }
    }),
  )

  // Tern agents -> OpenCode subagents. omp model roles (`@critic`) don't exist here: the session model runs them.
  const agents = []
  each(mdFiles(join(OMP, "agents")), (f) => {
    const { meta, body } = md(f)
    if (!meta.description) return
    const tools = meta.tools?.split(",").map((t) => t.trim())
    const can = (...t) => !tools || t.some((x) => tools.includes(x))
    agents.push({
      id: meta.name || basename(f, ".md"),
      name: meta.name || basename(f, ".md"),
      description: meta.description,
      system: body,
      edit: can("edit", "write"),
      bash: can("bash"),
    })
  })
  await reg("agents", () =>
    ctx.agent.transform((editor) => {
      const existingIds = editor.list().map((a) => a.id)
      for (const a of agents) {
        editor.update(a.id, (draft) => {
          draft.name = a.name
          draft.description = a.description
          draft.mode = "subagent"
          draft.system = a.system
          draft.permissions = setRule(setRule(setRule(setRule(draft.permissions ?? [], { action: "edit", resource: "**", effect: a.edit ? "allow" : "deny" }), { action: "write", resource: "**", effect: a.edit ? "allow" : "deny" }), { action: "bash", resource: "**", effect: a.bash ? "allow" : "deny" }), TERN_RULE)
        })
      }
      // each TernMCP_ask call asks first; "always" in the prompt keeps it quiet for the rest of the session
      for (const id of existingIds) {
        editor.update(id, (draft) => {
          draft.permissions = setRule(draft.permissions ?? [], TERN_RULE)
        })
      }
    }),
  )

  // Tern's MCP servers (global + this project), minus the ones Tern disabled.
  // Tern itself as a full agent (memory, bash, edit, eval, subagents): max $0.25 per call, one call at a time.
  // (V1 also set cfg.snapshot=false here; V2 keeps that as the top-level `snapshots` config instead.)
  const mcps = new Map()
  each([join(OMP, "mcp.json"), join(directory, ".omp", "mcp.json"), join(directory, ".mcp.json")], (file) => {
    const conf = json(file)
    for (const [name, s] of Object.entries(conf.mcpServers ?? {})) {
      if (conf.disabledServers?.includes(name) || s.disabled || mcps.has(name)) continue
      mcps.set(
        name,
        s.url
          ? { type: "remote", url: s.url, ...(s.headers && { headers: s.headers }) }
          : { type: "local", command: [s.command, ...(s.args ?? [])], ...(s.env && { environment: s.env }) },
      )
    }
  })
  if (!mcps.has("TernMCP")) {
    mcps.set("TernMCP", {
      type: "local",
      command: ["python", SERVER, "--max-cost", "0.25"],
      environment: { TERN_MCP_TIMEOUT: "580" },
      timeout: { execution: 600000 },
    })
  }
  await reg("mcp", () =>
    ctx.mcp.transform((editor) => {
      for (const [name, cfg] of mcps) editor.set(name, cfg)
    }),
  )

  log("config", {
    dir: directory,
    skills: skills.length,
    commands: commands.length,
    agents: agents.length,
    mcp: [...mcps.keys()],
    ternmcp: mcps.get("TernMCP")?.command?.join(" "),
  })
}

export default {
  id: "tern-link",
  setup: ternSetup,
  // V1-compat loader (Desktop/TUI side): same contributions through the old config hook.
  async server({ directory }) {
    return {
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
    }
  },
}
