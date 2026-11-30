<p align="center"><b>Türkçe</b> · <a href="README.en.md">English</a></p>

<p align="center">
  <img src="assets/readme-tr.svg" width="100%" alt="Tern-MCP: Tern ile OpenCode arasında iki yönlü köprü. OpenCode Zen'in ücretsiz modelleri Tern'de, Tern de OpenCode'da MCP aracı. Sayfada: ne işe yarar, nasıl çalışır, gerekenler, kurulum ve güncelleme, sürüm notları, ayarlar, bilmen gerekenler, sorun giderme, kaldırma, lisans.">
</p>

## Kopyalanabilir komutlar

Görseldeki yazılar kopyalanamaz; gereken her şey burada.

**Kurulum** (önce `npm i -g opencode-ai@1`):

```powershell
git clone https://github.com/yilmazhalilibr/Tern-MCP
cd Tern-MCP
.\Kur.cmd
```

**Güncelleme:**

```powershell
cd Tern-MCP
git pull
.\Kur.cmd
```

**Kontrol:**

```powershell
python $env:USERPROFILE\TernMCP\doctor.py
```

**Model listesi** (`%USERPROFILE%\TernMCP\models.txt`, ilk satır varsayılan):

```text
anthropic/claude-haiku-5-5
google/gemini-3.5-flash
```

**Başka MCP istemcileri** (Claude Desktop, Cursor; `<kullanıcı>` yerine kendi kullanıcı adın). Antigravity'ye Kur.cmd kendisi ekler (`%USERPROFILE%\.gemini\config\mcp_config.json`, `"timeoutSeconds": 300` ile); sonra Antigravity'yi yeniden başlat.

```json
{
  "mcpServers": {
    "TernMCP": { "command": "python", "args": ["C:\\Users\\<kullanıcı>\\TernMCP\\server.py"] }
  }
}
```

<sub>Görsel `python tools/readme_svg.py` ile üretilir. [MIT](LICENSE) lisansı.</sub>
