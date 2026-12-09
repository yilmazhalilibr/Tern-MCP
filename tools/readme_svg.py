"""Builds assets/readme-tr.svg and assets/readme-en.svg: the whole README as one picture per language.

GitHub shows a README SVG as a plain <img>: no clicks, scripts or external files. So the language switch is
two pages (README.md, README.en.md), and the diagrams in assets/ (banner, picker, how-it-works, install) are
inlined with their ids, classes and keyframes prefixed so their styles can't clash. Those diagram files are
the Turkish source; the EN page swaps their text through EN_TEXT and stops if a Turkish text is left over.

New release: add an entry at the top of CHANGES, run `python tools/readme_svg.py`, commit both SVGs.
"""
import html
import re
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"

# newest first. kind: new | fix | change. Each item: (kind, Turkish, English)
CHANGES = [
    ("1.3.0", "2026-12-09", [
        ("new", "Antigravity modelleri Tern'de: `antigravity` sağlayıcısı — Gemini 4 Hydrogen/Neon/Carbon, Claude Opus/Sonnet 5.5, Gemini 3.x Antigravity'nin yerel dil sunucusundan",
         "Antigravity models in Tern: the `antigravity` provider — Gemini 4 Hydrogen/Neon/Carbon, Claude Opus/Sonnet 5.5, Gemini 3.x from Antigravity's local language server"),
        ("new", "Antigravity kapalıyken headless dil sunucusu otomatik başlar; her Tern oturumu bir Antigravity konuşması olarak sürer",
         "The headless language server starts automatically when Antigravity is closed; each Tern session continues as one Antigravity conversation"),
    ]),
    ("1.2.0", "2026-11-30", [
        ("new", "Antigravity desteği: Kur.cmd TernMCP'yi Antigravity'nin MCP ayarına kendisi ekler",
         "Antigravity support: Kur.cmd adds TernMCP to Antigravity's MCP settings by itself"),
    ]),
    ("1.1.0", "2026-11-27", [
        ("new", "README artık tek bir görsel: Türkçe ve İngilizce iki sayfa", "README is now one picture: a Turkish and an English page"),
        ("new", "Sürüm notları: her güncellemede ne değiştiği burada", "Release notes: what changed in every update shows up here"),
        ("fix", "server.py açıklaması Antigravity'yi destekleniyor gibi göstermiyor", "server.py docs no longer claim Antigravity support"),
    ]),
    ("1.0.0", "2026-11-27", [
        ("new", "İlk açık sürüm: köprü, TernMCP ve Kur.cmd ile tek tık kurulum", "First public release: the bridge, TernMCP and one-click Kur.cmd"),
        ("new", "Model listesi `models.txt` dosyasında; bütün MCP istemcileri okur, güncellemeler dokunmaz",
         "Model list in `models.txt`: every MCP client reads it, updates never touch it"),
        ("new", "Kur.cmd güncellemede eski OpenCode sunucusunu kapatır", "Kur.cmd stops the stale OpenCode server on update"),
        ("fix", "OpenCode 2.x eklentiyi yüklemiyor: kurulum uyarır, 1.x sabitlendi", "OpenCode 2.x can't load the plugin: the installer warns, 1.x is pinned"),
    ]),
]

EN_TEXT = {
    "banner.svg": [
        ("Tern'den ücretsiz Zen modeline →", "Tern to a free Zen model →"),
        ("← TernMCP_ask: Tern'in hafızası ve araçları", "← TernMCP_ask: Tern's memory and tools"),
        ("tern-mcp/… modelleri", "tern-mcp/… models"),
        ("Tern'de ücretsiz modeller", "Free models in Tern"),
        ("Tern = MCP aracı", "Tern = MCP tool"),
        ("Kur.cmd ile tek tık", "One-click Kur.cmd"),
        ("MIT lisans", "MIT license"),
    ],
    "picker.svg": [
        ("Int: omp kataloğundaki puan · t/s: senin makinende ölçülen hız",
         "Int: score from omp's catalog · t/s: speed measured on your machine"),
        ("Ölçüm, model ilk kullanılınca dolar", "Filled in the first time you use a model"),
    ],
    "how-it-works.svg": [
        ("Tern ↔ OpenCode köprüsü", "Tern ↔ OpenCode bridge"),
        ("Tern'de seçilen ücretsiz OpenCode modeli, Tern'in hafızasına ve araçlarına TernMCP üzerinden geri ulaşır",
         "A free OpenCode model picked in Tern reaches back to Tern's memory and tools through TernMCP"),
        ("aynı hafıza", "same memory"),
        ("ve skill'ler", "and skills"),
        ("Tern sohbeti", "Tern chat"),
        ("omp sağlayıcı uzantısı", "omp provider extension"),
        ("serve · web arayüzü", "serve · web UI"),
        ("Zen ücretsiz model", "Free Zen model"),
        ("OpenCode'un Tern aracı", "OpenCode's Tern tool"),
        ("kilit · zaman aşımı · iptal", "lock · timeout · cancel"),
        ("omp -p · Tern ajanı", "omp -p · Tern agent"),
        ("hafıza · skill · bash · edit", "memory · skill · bash · edit"),
        ("kurallar · skill'ler · ajanlar · MCP'ler → OpenCode", "rules · skills · agents · MCPs → OpenCode"),
        ("link · server · plugin: tek zaman çizelgesi", "link · server · plugin: one timeline"),
        ("tek komut sağlık kontrolü · 0 model isteği", "one-command health check · 0 model calls"),
        ("istek: Tern → OpenCode → TernMCP → Tern ajanı", "request: Tern → OpenCode → TernMCP → Tern agent"),
        ("cevap: aynı yoldan geri", "answer: back the same way"),
    ],
    "install.svg": [
        ("Kurulum", "Install"),
        ("bir kere, iki dakika", "once, two minutes"),
        ("İndir", "Download"),
        ("ya da GitHub: Code › Download ZIP", "or on GitHub: Code › Download ZIP"),
        ("çift tıkla · 5 dosya kopyalanır", "double-click · copies 5 files"),
        ("eski dosyalar → .bak", "old files → .bak"),
        ("eksik araç varsa uyarır", "warns about missing tools"),
        ("Tern'de yeni oturum", "New session in Tern"),
        ("model seçicide seç, yaz", "pick it in the model picker, type"),
        ("Güncelleme", "Update"),
        ("ayarların korunur", "your settings stay"),
        ("eski sunucuyu kapatır", "stops the old server"),
        ("yeni Tern oturumu", "new Tern session"),
        ("sunucu yeni sürümle açılır", "server starts on the new version"),
        ("dokunulmaz", "never touched"),
        ("ZIP ile kurduysan: yeni ZIP'i aynı klasöre aç, sonra yine Kur.cmd.   Kontrol: python %USERPROFILE%\\TernMCP\\doctor.py",
         "Installed from a ZIP? Unzip the new one into the same folder, run Kur.cmd again.   Check: python %USERPROFILE%\\TernMCP\\doctor.py"),
    ],
}

W, M = 1000, 48  # page width, side margin
IW = W - 2 * M
FG, TEXT, MUTED, DIM, LINE, CARD, CODE = "#f8fafc", "#cbd5e1", "#94a3b8", "#64748b", "#1e293b", "#0f172a", "#020617"
BLUE, VIOLET, PINK, GREEN, AMBER = "#38bdf8", "#a78bfa", "#f472b6", "#34d399", "#fbbf24"
TURKISH = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
LANG = "tr"


def t(pair):
    return pair[0] if LANG == "tr" else pair[1]


def esc(s):
    return html.escape(s, quote=False)


def rich(s):
    """`code` -> monospace, **bold** -> bold."""
    out = []
    for part in re.split(r"(`[^`]+`|\*\*[^*]+\*\*)", s):
        if part.startswith("`"):
            out.append(f'<tspan class="m" fill="#e2e8f0">{esc(part[1:-1])}</tspan>')
        elif part.startswith("**"):
            out.append(f'<tspan font-weight="700" fill="{FG}">{esc(part[2:-2])}</tspan>')
        elif part:
            out.append(esc(part))
    return "".join(out)


def wrap(s, width, size):
    # ponytail: width from an average glyph size, not real font metrics; keep ~10% slack in the boxes
    s = re.sub(r"`[^`]+`|\*\*[^*]+\*\*", lambda m: m.group(0).replace(" ", "\u00a0"), s)
    per, lines, cur = max(8, int(width / (size * 0.53))), [], ""
    for word in s.split(" "):
        if cur and len(re.sub(r"`|\*\*", "", f"{cur} {word}")) > per:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}" if cur else word
    return lines + [cur]


def para(x, y, s, width, size=14, fill=TEXT, lh=1.55, weight=None):
    """Wrapped text whose first baseline is y + size; returns (svg, height)."""
    lines = wrap(s, width, size)
    step = round(size * lh, 1)
    spans = "".join(f'<tspan x="{x}" dy="{0 if i == 0 else step}">{rich(line)}</tspan>' for i, line in enumerate(lines))
    bold = f' font-weight="{weight}"' if weight else ""
    return f'<text x="{x}" y="{y + size}" font-size="{size}" fill="{fill}"{bold}>{spans}</text>', len(lines) * step


def code(x, y, w, lines, size=12.5):
    step = round(size * 1.6, 1)
    h = len(lines) * step + 22
    spans = "".join(f'<tspan x="{x + 16}" dy="{0 if i == 0 else step}">{esc(line)}</tspan>' for i, line in enumerate(lines))
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{CODE}" stroke="#334155"/>'
            f'<text x="{x + 16}" y="{y + 11 + size}" font-size="{size}" class="m" fill="#e2e8f0" xml:space="preserve">{spans}</text>', h)


def table(y, widths, header, rows, size=13.5):
    """widths: column widths summing to IW; a cell starting with '=' is monospace."""
    out = [f'<rect x="{M}" y="{y}" width="{IW}" height="38" rx="10" fill="#111a33"/>']
    x = M
    for w, cell in zip(widths, header):
        out.append(f'<text x="{x + 16}" y="{y + 24}" font-size="12" font-weight="700" letter-spacing="1" fill="{MUTED}">{esc(t(cell))}</text>')
        x += w
    y0, cy = y, y + 38
    for i, row in enumerate(rows):
        cells, h, x = [], 0, M
        for w, cell in zip(widths, row):
            s = t(cell) if isinstance(cell, tuple) else cell
            mono = s.startswith("=")
            svg, ch = para(x + 16, cy + 12, f"`{s[1:]}`" if mono and s[1:] else s.lstrip("="), w - 32, size - (1 if mono else 0))
            cells.append(svg)
            h, x = max(h, ch), x + w
        h += 24
        if i % 2:
            out.append(f'<rect x="{M}" y="{cy}" width="{IW}" height="{h}" fill="#0c1426"/>')
        out += cells + [f'<line x1="{M}" y1="{cy + h}" x2="{M + IW}" y2="{cy + h}" stroke="{LINE}"/>']
        cy += h
    return "".join(out), cy - y0


def head(y, num, title, kicker):
    return (f'<text x="{M}" y="{y + 14}" font-size="12" letter-spacing="3" fill="#7dd3fc">{num} · {esc(t(kicker))}</text>'
            f'<text x="{M}" y="{y + 48}" font-size="30" font-weight="800" fill="{FG}">{esc(t(title))}</text>'
            f'<rect x="{M}" y="{y + 62}" width="64" height="4" rx="2" fill="url(#accent)"/>', 84)


def diagram(y, name):
    s = (ASSETS / name).read_text(encoding="utf-8")
    if LANG == "en":
        for tr, en in EN_TEXT[name]:
            if f">{tr}<" not in s:
                sys.exit(f"{name}: text not found: {tr!r}")
            s = s.replace(f">{tr}<", f">{en}<")
        left = [x for x in re.findall(r">([^<>]+)<", s) if TURKISH.search(x)]
        if left:
            sys.exit(f"{name}: no English for {left}")
    p = re.sub(r"\W", "", name.split(".")[0]) + "-"
    for i in re.findall(r'\bid="([^"]+)"', s):
        s = re.sub(rf'(id="|#){re.escape(i)}(?![\w-])', rf"\g<1>{p}{i}", s)
    s = re.sub(r'class="([^"]+)"', lambda m: 'class="' + " ".join(p + c for c in m.group(1).split()) + '"', s)

    def css(m):
        body = m.group(2)
        names = re.findall(r"@keyframes\s+([\w-]+)", body)
        body = re.sub(r"\.([A-Za-z][\w-]*)", rf".{p}\1", body)
        body = re.sub(r"@keyframes\s+([\w-]+)", rf"@keyframes {p}\1", body)
        body = re.sub(r"(animation(?:-name)?\s*:\s*)([^;}]+)",
                      lambda a: a.group(1) + " ".join(p + w if w in names else w for w in a.group(2).split()), body)
        return m.group(1) + body + m.group(3)

    s = re.sub(r"(<style>)(.*?)(</style>)", css, s, flags=re.S)
    vb = re.search(r'viewBox="0 0 (\d+) (\d+)"', s)
    w, h = int(vb.group(1)), int(vb.group(2))
    s = re.sub(r"<svg\b[^>]*>", lambda m: re.sub(r'\s(width|height)="\d+"', "", m.group(0)).replace(
        "<svg", f'<svg x="{(W - w) // 2}" y="{y}" width="{w}" height="{h}"', 1), s, count=1)
    return s, h


def latest(y):
    ver, date, items = CHANGES[0]
    label = t(("SON SÜRÜM", "LATEST"))
    news = " · ".join(t(i[1:]) for i in items[:2])
    text, h = para(M + 290, y + 13, news, IW - 310, 13.5, TEXT)
    h = max(56, h + 26)
    return (f'<rect x="{M}" y="{y}" width="{IW}" height="{h}" rx="14" fill="{CARD}" stroke="{GREEN}" stroke-opacity=".55"/>'
            f'<circle cx="{M + 24}" cy="{y + h / 2}" r="5" fill="{GREEN}"/><circle cx="{M + 24}" cy="{y + h / 2}" r="5" fill="none" stroke="{GREEN}" class="ping"/>'
            f'<text x="{M + 40}" y="{y + h / 2 + 4}" font-size="11" letter-spacing="2" fill="{GREEN}">{label}</text>'
            f'<text x="{M + 130}" y="{y + h / 2 + 5}" font-size="15" font-weight="700" class="m" fill="{FG}">v{ver}</text>'
            f'<text x="{M + 195}" y="{y + h / 2 + 4}" font-size="11.5" fill="{DIM}">{date}</text>' + text.replace("<text", '<text font-style="italic"', 1), h)


def what(y):
    cards = [
        (AMBER, "Tern → OpenCode",
         ("OpenCode Zen'in ücretsiz modelleri Tern'in model seçicisine `tern-mcp/...` adıyla, TM rozetiyle gelir. Seçip yazarsın; cevap Tern'de akar, token ve hız (t/s) sayılır.",
          "OpenCode Zen's free models show up in Tern's model picker as `tern-mcp/...` with a TM badge. Pick one and type; the answer streams in Tern, tokens and speed (t/s) are counted.")),
        (PINK, "OpenCode → Tern",
         ("OpenCode'daki model zor bir işi `TernMCP_ask` aracıyla Tern'e devreder. Tern o işi kendi hafızası, skill'leri ve araçlarıyla (bash, dosya düzenleme) yapar.",
          "A model in OpenCode hands hard work to Tern with the `TernMCP_ask` tool. Tern does it with its own memory, skills and tools (bash, file edits).")),
        (GREEN, ("Tek ayar yeri", "One place for settings"),
         ("OpenCode her açılışta Tern'in kurallarını, skill'lerini, ajanlarını, komutlarını ve MCP sunucularını kendiliğinden yükler. Aynı ayarı iki yerde tutmazsın.",
          "Every time OpenCode starts it loads Tern's rules, skills, agents, commands and MCP servers. You never keep the same setting in two places.")),
    ]
    w = (IW - 40) / 3
    texts = [para(M + i * (w + 20) + 22, y + 58, t(c[2]), w - 44, 14) for i, c in enumerate(cards)]
    h = max(th for _, th in texts) + 80
    out = []
    for i, ((color, title, _), (svg, _)) in enumerate(zip(cards, texts)):
        x = M + i * (w + 20)
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" fill="{CARD}" stroke="{color}" stroke-opacity=".55"/>'
                   f'<rect x="{x + 22}" y="{y}" width="48" height="4" rx="2" fill="{color}"/>'
                   f'<text x="{x + 22}" y="{y + 40}" font-size="18" font-weight="700" fill="{color}">{esc(t(title) if isinstance(title, tuple) else title)}</text>{svg}')
    return "".join(out), h


def files(y):
    svg, h = table(y, [80, 300, IW - 380], [("ADIM", "STEP"), ("DOSYA", "FILE"), ("GÖREVİ", "WHAT IT DOES")], [
        ("2", "=omp/extensions/opencode-link.js",
         ("Zen'in ücretsiz modellerini Tern'e ekler. Tern açılınca OpenCode sunucusunu arka planda başlatır (`127.0.0.1:6274`) ve mesajları oraya iletir.",
          "Adds Zen's free models to Tern. When Tern opens it starts the OpenCode server in the background (`127.0.0.1:6274`) and forwards messages to it.")),
        ("3", "=opencode/plugin/tern.js",
         ("OpenCode'a Tern'in kurallarını, skill'lerini, ajanlarını, komutlarını, MCP sunucularını ve TernMCP'yi verir.",
          "Gives OpenCode Tern's rules, skills, agents, commands, MCP servers and TernMCP.")),
        ("5–7", "=TernMCP/server.py",
         ("MCP sunucusu, tek aracı `ask`. Her çağrıda `omp -p` ile tam bir Tern ajanı çalıştırır. Aynı anda tek çağrı; zaman aşımı ve iptal var. Hata veren model bir saat kenara alınır.",
          "The MCP server; its one tool is `ask`. Each call runs a full Tern agent with `omp -p`. One call at a time, with timeout and cancel. A model that fails is benched for an hour.")),
        ("", "=TernMCP/omp-overlay.yml",
         ("En fazla bir yeniden deneme. Model çökerse başka (pahalı) bir modele sessizce geçilmez, hata döner.",
          "At most one retry. If a model dies there is no silent switch to another (pricier) model; you get the error.")),
        ("", "=TernMCP/doctor.py", ("Hepsini tek komutla denetler. Model isteği yapmaz.", "Checks everything with one command. Sends no model request.")),
    ])
    note, nh = para(M, y + h + 14, t(("Python ve Node'un kendi kütüphaneleri dışında hiçbir paket kurulmaz.",
                                      "Nothing gets installed beyond Python's and Node's standard libraries.")), IW, 13.5, MUTED)
    return svg + note, h + 14 + nh


def requirements(y):
    svg, h = table(y, [IW - 380, 380], [("NE", "WHAT"), ("KONTROL", "CHECK")], [
        ("Windows", ""),
        (("Tern (`omp` komutu PATH'te)", "Tern (`omp` on PATH)"), "=omp --version"),
        (("Python 3 (`python` komutu PATH'te)", "Python 3 (`python` on PATH)"), "=python --version"),
        (("Node.js ve **OpenCode CLI 1.x**", "Node.js and **OpenCode CLI 1.x**"), "=npm i -g opencode-ai@1"),
    ])
    y2 = y + h + 18
    note, nh = para(M + 56, y2 + 16, t((
        "**OpenCode 2.x eklentiyi yüklemiyor** (\"Plugin must export a default definition...\" hatası). 1.19.5 ile denendi. Kur.cmd 1.x dışında bir sürüm görürse uyarır.",
        "**OpenCode 2.x does not load the plugin** (error \"Plugin must export a default definition...\"). Tested with 1.19.5. Kur.cmd warns when it finds anything but 1.x.")),
        IW - 80, 14)
    bh = nh + 34
    box = (f'<rect x="{M}" y="{y2}" width="{IW}" height="{bh}" rx="12" fill="#1c1408" stroke="{AMBER}" stroke-opacity=".6"/>'
           f'<rect x="{M}" y="{y2}" width="5" height="{bh}" rx="2" fill="{AMBER}"/>'
           f'<circle cx="{M + 30}" cy="{y2 + 27}" r="11" fill="{AMBER}"/><text x="{M + 30}" y="{y2 + 32}" text-anchor="middle" font-size="14" font-weight="800" fill="#1c1408">!</text>')
    return svg + box + note, h + 18 + bh


def copied(y):
    svg, h = table(y, [IW / 2, IW / 2], [("PAKETTEKİ DOSYA", "FILE IN THE PACKAGE"), ("GİTTİĞİ YER", "COPIED TO")], [
        ("=TernMCP\\server.py, doctor.py, omp-overlay.yml", "=%USERPROFILE%\\TernMCP\\"),
        ("=opencode\\plugin\\tern.js", "=%USERPROFILE%\\.config\\opencode\\plugin\\"),
        ("=omp\\extensions\\opencode-link.js", "=%USERPROFILE%\\.omp\\agent\\extensions\\"),
    ], size=13)
    return svg, h


def bullets(y, items, size=14):
    out, cy = [], y
    for color, s in items:
        svg, h = para(M + 28, cy, t(s), IW - 28, size)
        out.append(f'<circle cx="{M + 8}" cy="{cy + size * 0.65}" r="4.5" fill="{color}"/>{svg}')
        cy += h + 10
    return "".join(out), cy - y - 10


def update_notes(y):
    return bullets(y, [
        (VIOLET, ("**Kur.cmd** 5 dosyayı yenisiyle değiştirir, eskilerini `.bak` olarak saklar.",
                  "**Kur.cmd** replaces the 5 files and keeps the old ones as `.bak`.")),
        (PINK, ("Çalışan OpenCode sunucusunu (port 6274) kapatır; yoksa eski `tern.js` ve `server.py` ile çalışmaya devam ederdi. Tern'de açtığın ilk yeni oturumda yeni sürümle kendiliğinden açılır.",
                "It stops the running OpenCode server (port 6274), which would otherwise keep running the old `tern.js` and `server.py`. Your next new Tern session starts it again on the new version.")),
        (GREEN, ("**Dokunulmayanlar:** `TernMCP\\models.txt`, `TernMCP\\logs`, `TernMCP\\sessions`, OpenCode ve Tern ayarların. Antigravity'nin `mcp_config.json` dosyasında `TernMCP` girdisi yoksa eklenir; varsa yalnızca `server.py` yolu güncellenir, eklediğin `args` ve `env` kalır. İlk kurulumdan önceki dosya `.bak` olarak saklanır.",
                 "**Never touched:** `TernMCP\\models.txt`, `TernMCP\\logs`, `TernMCP\\sessions`, your OpenCode and Tern settings. In Antigravity's `mcp_config.json` the `TernMCP` entry is added if missing; if present only its `server.py` path is updated, your extra `args` and `env` stay. The file from before the first install is kept as `.bak`.")),
        (AMBER, ("`tern.js` içinde elle bir şey değiştirdiysen (ör. `--max-cost`) yeni dosyada tekrar yap; eski hali `tern.js.bak` dosyasında.",
                 "Changed something by hand in `tern.js` (e.g. `--max-cost`)? Redo it in the new file; the old one is `tern.js.bak`.")),
        (BLUE, ("**Kontrol:** `python %USERPROFILE%\\TernMCP\\doctor.py` - her satır ok, bilgi, UYARI ya da HATA; sorun yoksa son satır \"SONUÇ: 0 hata, 0 uyarı (sorun yok)\".",
                "**Check:** `python %USERPROFILE%\\TernMCP\\doctor.py` - every line starts with ok, bilgi, UYARI or HATA (it speaks Turkish); all good when the last line says \"0 hata, 0 uyarı\" (0 errors, 0 warnings).")),
    ])


def changelog(y):
    tags = {"new": (("YENİ", "NEW"), GREEN), "fix": (("DÜZELTME", "FIX"), AMBER), "change": (("DEĞİŞTİ", "CHANGED"), VIOLET)}
    out, cy, x = [], y, M + 170
    for n, (ver, date, items) in enumerate(CHANGES):
        rows, ry = [], cy + 20
        for kind, *text in items:
            label, color = tags[kind]
            svg, h = para(x + 112, ry, t(text), IW - 170 - 136, 14)
            rows.append(f'<rect x="{x + 12}" y="{ry + 1}" width="88" height="20" rx="10" fill="{color}" fill-opacity=".15" stroke="{color}" stroke-opacity=".6"/>'
                        f'<text x="{x + 56}" y="{ry + 15}" text-anchor="middle" font-size="10.5" font-weight="700" letter-spacing="1" fill="{color}">{t(label)}</text>{svg}')
            ry += max(h, 22) + 10
        h = ry - cy + 10
        color = GREEN if n == 0 else "#334155"
        out.append(f'<rect x="{x}" y="{cy}" width="{IW - 170}" height="{h}" rx="14" fill="{CARD}" stroke="{color}" stroke-opacity=".6"/>'
                   f'<circle cx="{M + 18}" cy="{cy + 30}" r="7" fill="{color}"/>'
                   f'<text x="{M + 38}" y="{cy + 36}" font-size="20" font-weight="800" class="m" fill="{FG}">v{ver}</text>'
                   f'<text x="{M + 38}" y="{cy + 58}" font-size="12" fill="{DIM}">{date}</text>'
                   + (f'<text x="{M + 38}" y="{cy + 80}" font-size="10.5" letter-spacing="2" fill="{GREEN}">{t(("EN YENİ", "LATEST"))}</text>' if n == 0 else "")
                   + "".join(rows))
        cy += h + 16
    line = f'<line x1="{M + 18}" y1="{y + 30}" x2="{M + 18}" y2="{cy - 16}" stroke="#334155" stroke-width="2" stroke-dasharray="3 6"/>'
    return line + "".join(out), cy - 16 - y


def settings(y):
    out = []
    title1 = f'<text x="{M}" y="{y + 18}" font-size="18" font-weight="700" fill="{BLUE}">{esc(t(("TernMCP hangi modelle çalışsın?", "Which models may TernMCP use?")))}</text>'
    p1, h1 = para(M, y + 32, t((
        "`%USERPROFILE%\\TernMCP\\models.txt` dosyasını oluştur: her satıra bir model, ilk satır varsayılan, `#` sonrası açıklama. Kullanabileceğin modelleri `omp models` listeler. Liste OpenCode dahil bütün MCP istemcilerinde geçerli; listede olmayan model reddedilir. Dosya yoksa Tern'in varsayılan modeli kullanılır. Güncellemeler bu dosyaya dokunmaz; değişiklik TernMCP yeniden başlayınca geçerli olur.",
        "Create `%USERPROFILE%\\TernMCP\\models.txt`: one model per line, the first one is the default, text after `#` is a comment. `omp models` lists the models you can use. The list applies to every MCP client, OpenCode included; a model that is not on it is refused. No file means Tern's default model. Updates never touch this file; a change applies once TernMCP restarts.")),
        IW - 360, 14)
    c1, ch1 = code(M + IW - 330, y + 34, 330, [t(("# ilk satır varsayılan", "# first line = default")), "anthropic/claude-haiku-5-5", "google/gemini-3.5-flash"])
    out += [title1, p1, c1]
    cy = y + 34 + max(h1, ch1) + 30
    out.append(f'<text x="{M}" y="{cy + 18}" font-size="18" font-weight="700" fill="{AMBER}">{esc(t(("Çağrı başına harcama sınırı", "Spending cap per call")))}</text>')
    p2, h2 = para(M, cy + 32, t(("`tern.js` içindeki `\"--max-cost\", \"0.25\"` (dolar). Ücretli bir modelin tek bir TernMCP çağrısında bu tutarı aşmasını engeller.",
                                 "`\"--max-cost\", \"0.25\"` in `tern.js` (US dollars). Stops a paid model from spending more than that in one TernMCP call.")), IW, 14)
    out.append(p2)
    cy += 32 + h2 + 30
    out.append(f'<text x="{M}" y="{cy + 18}" font-size="18" font-weight="700" fill="{VIOLET}">{esc(t(("Başka MCP istemcileri (Antigravity, Claude Desktop, Cursor ...)", "Other MCP clients (Antigravity, Claude Desktop, Cursor ...)")))}</text>')
    p3, h3 = para(M, cy + 32, t((
        "İstemcinin `mcpServers` ayarına ekle (kopyalanabilir hâli bu görselin altında). Bu hâliyle Tern yalnızca dosya okur; tam yetki (bash, düzenleme, hafıza) için `args` sonuna `\"--max-cost\", \"0.25\"` ekle. Antigravity'ye Kur.cmd kendisi ekler (`%USERPROFILE%\\.gemini\\config\\mcp_config.json`, `\"timeoutSeconds\": 300` ile: Antigravity'nin varsayılan 180 sn süresi bir Tern işine yetmez); sonra Antigravity'yi yeniden başlat.",
        "Add this to the client's `mcpServers` setting (a copyable version is below this picture). As is, Tern only reads files; for full power (bash, edits, memory) append `\"--max-cost\", \"0.25\"` to `args`. Kur.cmd adds it to Antigravity by itself (`%USERPROFILE%\\.gemini\\config\\mcp_config.json`, with `\"timeoutSeconds\": 300`: Antigravity's default 180 s is too short for a Tern run); restart Antigravity afterwards.")),
        IW - 470, 14)
    user = t(("<kullanıcı>", "<user>"))
    c3, ch3 = code(M + IW - 440, cy + 34, 440, ['{ "mcpServers": {', '  "TernMCP": {', '    "command": "python",',
                                                f'    "args": ["C:\\\\Users\\\\{user}\\\\TernMCP\\\\server.py"]', "} } }"], 12)
    out += [p3, c3]
    cy += 34 + max(h3, ch3)
    return "".join(out), cy - y


def good_to_know(y):
    return bullets(y, [
        (PINK, ("**Kota.** TernMCP'ye gelen her istek senin Tern hesabın ve modellerinle çalışır. Ücretli bir model seçtiysen senin kotandan düşer.",
                "**Quota.** Every TernMCP request runs on your Tern account and models. A paid model spends your quota.")),
        (AMBER, ("**Ücretsiz modeller.** `tern-mcp/...` modelleri OpenCode Zen'in ücretsiz modelleridir. Zen kalan ücretsiz kotayı göstermiyor; kota dolunca sohbette ⚠ satırı çıkar.",
                 "**Free models.** `tern-mcp/...` are OpenCode Zen's free models. Zen does not show the free quota left; when it runs out a ⚠ line shows up in the chat.")),
        (VIOLET, ("**Snapshot kapalı.** OpenCode'un snapshot özelliği kapatılır: büyük klasörlerde her adımda dosyaları kopyalayıp dakikalarca bekletiyordu. Bu yüzden OpenCode web arayüzündeki geri alma çalışmaz.",
                  "**Snapshot off.** OpenCode's snapshot feature is turned off: in big folders it copied files at every step and stalled for minutes. So undo in the OpenCode web UI does not work.")),
        (BLUE, ("**Kayıt.** `%USERPROFILE%\\TernMCP\\logs\\tern-link.jsonl`: süre, token ve hatalar. İstemler ve cevaplar yazılmaz.",
                "**Log.** `%USERPROFILE%\\TernMCP\\logs\\tern-link.jsonl`: timing, tokens and errors. Prompts and answers are never written.")),
        (GREEN, ("**Ağ.** OpenCode sunucusu yalnızca `127.0.0.1` adresini dinler, dışarıya açık değildir.",
                 "**Network.** The OpenCode server listens on `127.0.0.1` only; nothing is exposed.")),
    ])


def trouble(y):
    return table(y, [IW * 0.4, IW * 0.6], [("BELİRTİ", "SYMPTOM"), ("ÇÖZÜM", "FIX")], [
        (("Model seçicide `tern-mcp` yok", "No `tern-mcp` in the model picker"),
         ("Tern'i kapatıp aç. `doctor.py` çalıştır: Dosyalar bölümünde HATA var mı?", "Restart Tern. Run `doctor.py`: any HATA (error) in the files part?")),
        (("OpenCode'da `TernMCP_ask` aracı yok", "No `TernMCP_ask` tool in OpenCode"),
         ("`opencode --version` 1.x olmalı. `doctor.py`: TernMCP komutu ve MCP TernMCP satırları.", "`opencode --version` must be 1.x. `doctor.py`: the TernMCP command and MCP TernMCP lines.")),
        (("\"sunucu açıldıktan sonra değişmiş\" uyarısı", "Warning \"sunucu açıldıktan sonra değişmiş\" (changed after start)"),
         ("Sunucu hâlâ eski dosyayla çalışıyor. `Kur.cmd`'yi tekrar çalıştır, Tern'de yeni oturum aç.", "The server still runs the old file. Run `Kur.cmd` again, open a new Tern session.")),
        (("Sohbette ⚠ satırı", "A ⚠ line in the chat"),
         ("Zen ücretsiz kotası doldu ya da model geçici olarak düştü. Başka bir `tern-mcp/...` modeli seç.", "Zen's free quota ran out or the model is down for a while. Pick another `tern-mcp/...` model.")),
        (("OpenCode sunucusu çalışmıyor", "OpenCode server not running"),
         ("Tern'de yeni oturum aç (sunucuyu o başlatır) ya da elle: `opencode serve --port 6274 --hostname 127.0.0.1`",
          "Open a new Tern session (it starts the server) or by hand: `opencode serve --port 6274 --hostname 127.0.0.1`")),
    ])


def footer(y):
    w = (IW - 20) / 2
    rm, rh = para(M + 22, y + 44, t(("Şunları sil:", "Delete:")) + " `%USERPROFILE%\\TernMCP` · `%USERPROFILE%\\.config\\opencode\\plugin\\tern.js` · "
                  "`%USERPROFILE%\\.omp\\agent\\extensions\\opencode-link.js` · "
                  + t(("Antigravity'de `%USERPROFILE%\\.gemini\\config\\mcp_config.json` içindeki `TernMCP` girdisi",
                       "in Antigravity, the `TernMCP` entry of `%USERPROFILE%\\.gemini\\config\\mcp_config.json`")), w - 44, 13.5)
    lic, lh = para(M + w + 42, y + 44, t(("MIT lisansı. Bu proje OpenCode'un ya da Tern'in resmî bir parçası değildir.",
                                          "MIT license. This project is not an official part of OpenCode or Tern.")), w - 44, 13.5)
    h = max(rh, lh) + 64
    return (f'<rect x="{M}" y="{y}" width="{w}" height="{h}" rx="14" fill="{CARD}" stroke="#334155"/>'
            f'<text x="{M + 22}" y="{y + 32}" font-size="17" font-weight="700" fill="{FG}">{esc(t(("Kaldırma", "Uninstall")))}</text>{rm}'
            f'<rect x="{M + w + 20}" y="{y}" width="{w}" height="{h}" rx="14" fill="{CARD}" stroke="#334155"/>'
            f'<text x="{M + w + 42}" y="{y + 32}" font-size="17" font-weight="700" fill="{FG}">{esc(t(("Lisans", "License")))}</text>{lic}', h)


def build(lang):
    global LANG
    LANG = lang
    parts, y = [], 20

    def put(fn, *args, gap=40):
        nonlocal y
        svg, h = fn(y, *args)
        parts.append(svg)
        y += h + gap

    put(diagram, "banner.svg", gap=16)
    put(latest, gap=56)
    put(head, "01", ("Ne işe yarar?", "What does it do?"), ("İKİ YÖNLÜ BİR KÖPRÜ", "A TWO-WAY BRIDGE"), gap=8)
    put(what, gap=24)
    put(diagram, "picker.svg", gap=64)
    put(head, "02", ("Nasıl çalışır?", "How does it work?"), ("İSTEK VE CEVABIN YOLU", "WHERE A REQUEST GOES"), gap=8)
    put(diagram, "how-it-works.svg", gap=24)
    put(files, gap=64)
    put(head, "03", ("Gerekenler", "Requirements"), ("KURMADAN ÖNCE", "BEFORE YOU INSTALL"), gap=8)
    put(requirements, gap=64)
    put(head, "04", ("Kurulum ve güncelleme", "Install and update"), ("İKİ DAKİKA", "TWO MINUTES"), gap=8)
    put(diagram, "install.svg", gap=24)
    put(copied, gap=24)
    put(update_notes, gap=64)
    put(head, "05", ("Güncellemeler", "Updates"), ("HER SÜRÜMDE NE DEĞİŞTİ", "WHAT CHANGED IN EACH RELEASE"), gap=8)
    put(changelog, gap=64)
    put(head, "06", ("Ayarlar", "Settings"), ("İSTERSEN", "OPTIONAL"), gap=12)
    put(settings, gap=64)
    put(head, "07", ("Bilmen gerekenler", "Good to know"), ("KOTA · GİZLİLİK · AĞ", "QUOTA · PRIVACY · NETWORK"), gap=12)
    put(good_to_know, gap=64)
    put(head, "08", ("Sorun giderme", "Troubleshooting"), ("BELİRTİ → ÇÖZÜM", "SYMPTOM → FIX"), gap=8)
    put(trouble, gap=48)
    put(footer, gap=28)

    y = round(y)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 {W} {y}" '
            f'width="{W}" height="{y}" font-family="Segoe UI, Helvetica, Arial, sans-serif">\n'
            '<style>.m{font-family:Cascadia Mono, Consolas, Menlo, monospace}'
            '.ping{animation:ping 2s ease-out infinite;transform-box:fill-box;transform-origin:center}'
            '@keyframes ping{to{transform:scale(3);opacity:0}}</style>\n'
            '<defs><linearGradient id="pg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0b1120"/>'
            '<stop offset=".5" stop-color="#0f1430"/><stop offset="1" stop-color="#0b1120"/></linearGradient>'
            f'<linearGradient id="accent" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{PINK}"/>'
            f'<stop offset="1" stop-color="{VIOLET}"/></linearGradient></defs>\n'
            f'<rect width="{W}" height="{y}" rx="24" fill="url(#pg)"/>\n' + "\n".join(parts) + "\n</svg>\n")


if __name__ == "__main__":
    for lang in ("tr", "en"):
        out = ASSETS / f"readme-{lang}.svg"
        out.write_text(build(lang), encoding="utf-8")
        print(f"{out.name}: {out.stat().st_size // 1024} KB")
