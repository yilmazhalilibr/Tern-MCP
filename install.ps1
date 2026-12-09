# Tern-MCP kurulumu: dosyalari ev klasorune kopyalar. Ayni adli eski dosya varsa .bak olarak saklanir.
# Calistirma: Kur.cmd'ye cift tikla ya da  powershell -ExecutionPolicy Bypass -File install.ps1
param([string]$To = $env:USERPROFILE)
$ErrorActionPreference = "Stop"

foreach ($cmd in "python", "omp", "opencode") {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
        Write-Warning "$cmd bulunamadi (PATH). README.md > Gerekenler"
    }
}
$oc = Get-Command opencode -ErrorAction SilentlyContinue
if ($oc -and -not ((& opencode --version) -match '^(opencode v?)?[12]\.')) {
    Write-Warning "OpenCode $(& opencode --version) bulundu; beklenmeyen surum (1.x / 2.x desteklenir)."
}

$files = [ordered]@{
    "TernMCP\server.py"               = "TernMCP\server.py"
    "TernMCP\doctor.py"               = "TernMCP\doctor.py"
    "TernMCP\omp-overlay.yml"         = "TernMCP\omp-overlay.yml"
    "opencode\plugin\tern.js"         = ".config\opencode\plugin\tern.js"
    "omp\extensions\opencode-link.js" = ".omp\agent\extensions\opencode-link.js"
    "omp\extensions\antigravity-link.js" = ".omp\agent\extensions\antigravity-link.js"
}
# models.txt (your TernMCP model list) is never shipped, so an update keeps it
foreach ($f in $files.GetEnumerator()) {
    $dst = Join-Path $To $f.Value
    New-Item -ItemType Directory -Force (Split-Path $dst) | Out-Null
    if (Test-Path $dst) { Copy-Item $dst "$dst.bak" -Force }
    Copy-Item (Join-Path $PSScriptRoot $f.Key) $dst -Force
    Write-Host "ok  $dst"
}
New-Item -ItemType Directory -Force (Join-Path $To "TernMCP\logs"), (Join-Path $To "TernMCP\sessions") | Out-Null

# Antigravity: add TernMCP (read-only) to its global MCP config; its other servers stay as they are
$ag = Join-Path $To ".gemini\config"
if (Test-Path $ag) {
    $cfgPath = Join-Path $ag "mcp_config.json"
    try {
        $raw = if (Test-Path $cfgPath) { Get-Content $cfgPath -Raw -Encoding UTF8 } else { "" }
        $cfg = if ($raw -and $raw.Trim()) { $raw | ConvertFrom-Json } else { [pscustomobject]@{} }
        if (-not $cfg.mcpServers) { $cfg | Add-Member mcpServers ([pscustomobject]@{}) -Force }
        $server = [string](Join-Path $To "TernMCP\server.py")
        $old = $cfg.mcpServers.TernMCP
        if ($old) {
            # keep the user's entry (extra args such as --max-cost, env); only point it at this server.py
            if ($old.args) { $old.args[0] = $server } else { $old | Add-Member args @($server) -Force }
        } else {
            $old = [pscustomobject]@{ command = "python"; args = @($server) }
            $cfg.mcpServers | Add-Member TernMCP $old
        }
        # Antigravity's default tool timeout (180 s) is shorter than one Tern run (server.py stops it at 280 s)
        if (-not $old.timeoutSeconds) { $old | Add-Member timeoutSeconds 300 -Force }
        # .bak = the file before the first Kur.cmd run; later runs must not overwrite it
        if ((Test-Path $cfgPath) -and -not (Test-Path "$cfgPath.bak")) { Copy-Item $cfgPath "$cfgPath.bak" }
        # no BOM: Antigravity's language server is Go, and Go's JSON decoder rejects a BOM
        [IO.File]::WriteAllText($cfgPath, ($cfg | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding $false))
        Write-Host "ok  $cfgPath (Antigravity: TernMCP; Antigravity'yi yeniden baslat)"
    } catch {
        Write-Warning "Antigravity ayari yazilamadi ($cfgPath): $_  README > Baska MCP istemcileri"
    }
}

# a running OpenCode server keeps the old tern.js/server.py; stop it and the next Tern session starts it again
if ($To -eq $env:USERPROFILE) {
    Get-NetTCPConnection -LocalPort 6274 -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
        $p = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue
        if ($p -and $p.ProcessName -like "opencode*") {
            Stop-Process -Id $p.Id -Force
            Write-Host "OpenCode sunucusu (6274) kapatildi; yeni Tern oturumunda guncel haliyle acilir."
        }
    }
}

Write-Host ""
Write-Host "Kuruldu. Tern'de yeni oturum ac: model listesinde 'tern-mcp' (TM) ve 'antigravity' (A) gorunur."
Write-Host "Kontrol: python `"$To\TernMCP\doctor.py`""
