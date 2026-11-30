<p align="center"><a href="README.md">Türkçe</a> · <b>English</b></p>

<p align="center">
  <img src="assets/readme-en.svg" width="100%" alt="Tern-MCP: a two-way bridge between Tern and OpenCode. OpenCode Zen's free models in Tern, and Tern as an MCP tool in OpenCode. On this page: what it does, how it works, requirements, install and update, release notes, settings, good to know, troubleshooting, uninstall, license.">
</p>

## Copyable commands

Text in the picture can't be copied; everything you need is here.

**Install** (first `npm i -g opencode-ai@1`):

```powershell
git clone https://github.com/yilmazhalilibr/Tern-MCP
cd Tern-MCP
.\Kur.cmd
```

**Update:**

```powershell
cd Tern-MCP
git pull
.\Kur.cmd
```

**Check:**

```powershell
python $env:USERPROFILE\TernMCP\doctor.py
```

**Model list** (`%USERPROFILE%\TernMCP\models.txt`, first line = default):

```text
anthropic/claude-haiku-5-5
google/gemini-3.5-flash
```

**Other MCP clients** (Claude Desktop, Cursor; put your user name in place of `<user>`). Kur.cmd adds it to Antigravity by itself (`%USERPROFILE%\.gemini\config\mcp_config.json`, plus `"timeoutSeconds": 300`); restart Antigravity afterwards.

```json
{
  "mcpServers": {
    "TernMCP": { "command": "python", "args": ["C:\\Users\\<user>\\TernMCP\\server.py"] }
  }
}
```

<sub>The picture is built with `python tools/readme_svg.py`. [MIT](LICENSE) license.</sub>
