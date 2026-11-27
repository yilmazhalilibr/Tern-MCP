<p align="center">
  <img src="assets/banner.svg" alt="Tern-MCP: Tern ile OpenCode arasında iki yönlü köprü" width="100%">
</p>

<p align="center">
  <img alt="Windows" src="https://img.shields.io/badge/platform-Windows-0078D6?logo=windows&logoColor=white">
  <img alt="OpenCode 1.x" src="https://img.shields.io/badge/OpenCode-1.x-34d399">
  <img alt="Python 3" src="https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white">
  <img alt="Bağımlılık yok" src="https://img.shields.io/badge/ek%20paket-yok-fbbf24">
  <a href="LICENSE"><img alt="MIT lisans" src="https://img.shields.io/badge/lisans-MIT-a78bfa"></a>
</p>

<p align="center"><i>Connects Tern / <a href="https://github.com/can1357/oh-my-pi">omp</a> with <a href="https://opencode.ai">OpenCode</a> on Windows:<br>free OpenCode Zen models in Tern's model picker, and Tern as an MCP tool inside OpenCode and other MCP clients.</i></p>

---

## Ne işe yarar?

İki yönlü bir köprü:

- **Tern → OpenCode.** OpenCode Zen'in ücretsiz modelleri Tern'in model seçicisine `tern-mcp/...` adıyla, **TM** rozetiyle gelir. Seçip yazarsın, cevap Tern'de akar, token ve hız (t/s) sayılır.
- **OpenCode → Tern.** OpenCode'daki model zor bir işi `TernMCP_ask` aracıyla Tern'e devreder. Tern o işi kendi hafızası, skill'leri ve araçlarıyla (bash, dosya düzenleme) yapar.
- **Tek ayar yeri.** OpenCode her açılışta Tern'in kurallarını, skill'lerini, ajanlarını, komutlarını ve MCP sunucularını kendiliğinden yükler. Aynı ayarı iki yerde tutmazsın.

<p align="center">
  <img src="assets/picker.svg" alt="Tern model seçicisinde TM rozetli tern-mcp modelleri ve ayrıntı paneli" width="100%">
</p>

## Nasıl çalışır?

<p align="center">
  <img src="assets/how-it-works.svg" alt="İstek Tern'den OpenCode'a, oradan TernMCP ile Tern ajanına gider; cevap aynı yoldan döner" width="100%">
</p>

| Adım | Dosya | Görevi |
|:-:|---|---|
| 2 | `omp/extensions/opencode-link.js` | Zen'in ücretsiz modellerini Tern'e ekler. Tern açılınca OpenCode sunucusunu arka planda başlatır (`127.0.0.1:6274`) ve mesajları oraya iletir. |
| 3 | `opencode/plugin/tern.js` | OpenCode'a Tern'in kurallarını, skill'lerini, ajanlarını, komutlarını, MCP sunucularını ve TernMCP'yi verir. |
| 5–7 | `TernMCP/server.py` | MCP sunucusu, tek aracı `ask`. Her çağrıda `omp -p` ile tam bir Tern ajanı çalıştırır. Aynı anda tek çağrı çalışır; zaman aşımı ve iptal desteklenir. Hata veren model bir süre kenara alınır. |
| | `TernMCP/omp-overlay.yml` | TernMCP çağrılarında en fazla bir yeniden deneme yapılır. Model çökerse başka (pahalı) bir modele sessizce geçilmez, hata döner. |
| | `TernMCP/doctor.py` | Hepsini tek komutla denetler. Model isteği yapmaz. |

Python ve Node'un kendi kütüphaneleri dışında hiçbir paket kurulmaz.

## Gerekenler

| Ne | Nasıl kontrol edilir |
|---|---|
| Windows | |
| Tern (`omp` komutu PATH'te) | `omp --version` |
| Python 3 (`python` komutu PATH'te) | `python --version` |
| Node.js ve **OpenCode CLI 1.x** | `npm i -g opencode-ai@1`, sonra `opencode --version` |

> [!IMPORTANT]
> OpenCode 2.x eklentiyi yüklemiyor (`Plugin must export a default definition...` hatası verir). 1.19.5 ile denendi. Kurulum betiği 1.x dışında bir sürüm görürse uyarır.

## Kurulum

<p align="center">
  <img src="assets/install.svg" alt="Kurulum: indir, Kur.cmd, Tern'de yeni oturum. Güncelleme: git pull, Kur.cmd, yeni oturum" width="100%">
</p>

1. **İndir**

   ```powershell
   git clone https://github.com/yilmazhalilibr/Tern-MCP
   ```

   Git yoksa: bu sayfada **Code › Download ZIP**, sonra ZIP'i bir klasöre aç.

2. **Kur.** Klasördeki `Kur.cmd` dosyasına çift tıkla. Şu dosyalar ev klasörüne (`%USERPROFILE%`) kopyalanır:

   | Paketteki dosya | Gittiği yer |
   |---|---|
   | `TernMCP\server.py`, `doctor.py`, `omp-overlay.yml` | `%USERPROFILE%\TernMCP\` |
   | `opencode\plugin\tern.js` | `%USERPROFILE%\.config\opencode\plugin\` |
   | `omp\extensions\opencode-link.js` | `%USERPROFILE%\.omp\agent\extensions\` |

   Aynı adlı eski bir dosya varsa önce `.bak` olarak saklanır.

3. **Kullan.** Tern'de yeni bir oturum aç. Model seçicide `tern-mcp` sağlayıcısındaki bir modeli seç ve yaz.

**Kontrol:**

```powershell
python %USERPROFILE%\TernMCP\doctor.py
```

Her satır `ok`, `bilgi`, `UYARI` ya da `HATA` ile başlar. Her şey yolundaysa son satır `SONUÇ: 0 hata, 0 uyarı (sorun yok)` olur.

## Güncelleme

```powershell
cd Tern-MCP
git pull
.\Kur.cmd
```

Sonra Tern'de yeni bir oturum aç.

- `Kur.cmd` 5 dosyayı yenisiyle değiştirir; eskilerini `.bak` olarak saklar.
- Çalışan OpenCode sunucusunu (port 6274) da kapatır. Kapatmasa eski `tern.js` ve `server.py` ile çalışmaya devam ederdi. Sunucu, Tern'de açtığın ilk yeni oturumda yeni sürümle kendiliğinden açılır.
- **Dokunulmayanlar:** `TernMCP\models.txt` (model listen), `TernMCP\logs`, `TernMCP\sessions`, OpenCode ve Tern ayarların.
- `tern.js` içinde elle bir şey değiştirdiysen (ör. `--max-cost`), değişikliği yeni dosyaya tekrar yap. Eski hali `tern.js.bak` dosyasında durur.
- ZIP ile kurduysan: yeni ZIP'i indirip aynı klasöre aç, sonra yine `Kur.cmd`.
- Neyin değiştiğini görmek için GitHub'daki **Commits** listesine bak.

## Ayarlar

### TernMCP hangi modelle çalışsın?

`%USERPROFILE%\TernMCP\models.txt` dosyasını oluştur. Her satıra bir model yaz; ilk satır varsayılan olur, `#` sonrası açıklamadır. Kullanabileceğin modelleri `omp models` listeler.

```text
# ilk satır varsayılan
anthropic/claude-haiku-5-5
google/gemini-3.5-flash
```

Bu liste OpenCode dahil bütün MCP istemcilerinde geçerlidir. İstemci listede olmayan bir model isterse reddedilir; hata veren model bir saat kenara alınır. Dosya yoksa Tern'in varsayılan modeli kullanılır ve istemci istediği modeli seçebilir.

Güncellemeler bu dosyaya dokunmaz. Değişiklik TernMCP yeniden başlayınca geçerli olur: OpenCode için `Kur.cmd`'yi tekrar çalıştır, diğer istemcileri kapatıp aç.

### Çağrı başına harcama sınırı

`tern.js` içindeki `"--max-cost", "0.25"` (dolar). Ücretli bir modelin tek bir TernMCP çağrısında bu tutarı aşmasını engeller.

### Başka MCP istemcileri (Claude Desktop, Cursor ...)

İstemcinin `mcpServers` ayarına ekle. `<kullanıcı>` yerine kendi kullanıcı adını yaz:

```json
{
  "mcpServers": {
    "TernMCP": { "command": "python", "args": ["C:\\Users\\<kullanıcı>\\TernMCP\\server.py"] }
  }
}
```

Bu hâliyle Tern yalnızca dosya okur. Tam yetki (bash, düzenleme, hafıza) için `args` listesinin sonuna `"--max-cost", "0.25"` ekle.

Antigravity desteği daha sonra eklenecek.

## Bilmen gerekenler

- **Kota.** TernMCP'ye gelen her istek senin Tern hesabın ve modellerinle çalışır. Ücretli bir model seçtiysen senin kotandan düşer.
- **Ücretsiz modeller.** `tern-mcp/...` modelleri OpenCode Zen'in ücretsiz modelleridir. Zen kalan ücretsiz kotayı göstermiyor; kota dolunca sohbette ⚠ satırı çıkar.
- **Snapshot kapalı.** OpenCode'un "snapshot" özelliği kapatılır, çünkü büyük klasörlerde her adımda dosyaları kopyalayıp dakikalarca bekletiyordu. Bu yüzden OpenCode web arayüzündeki geri alma çalışmaz.
- **Kayıt.** Tüm kayıtlar `%USERPROFILE%\TernMCP\logs\tern-link.jsonl` dosyasına yazılır: süre, token ve hatalar. İstemler ve cevaplar yazılmaz.
- **Ağ.** OpenCode sunucusu yalnızca `127.0.0.1` adresini dinler, dışarıya açık değildir.

## Sorun giderme

| Belirti | Çözüm |
|---|---|
| Model seçicide `tern-mcp` yok | Tern'i kapatıp aç. `doctor.py` çalıştır: `Dosyalar` bölümünde `HATA` var mı? |
| OpenCode'da `TernMCP_ask` aracı yok | `opencode --version` 1.x olmalı. `doctor.py` → `TernMCP komutu` ve `MCP TernMCP` satırları. |
| `... sunucu açıldıktan sonra değişmiş` uyarısı | Sunucu hâlâ eski dosyayla çalışıyor. `Kur.cmd`'yi tekrar çalıştır, sonra Tern'de yeni oturum aç. |
| Sohbette ⚠ satırı | Zen ücretsiz kotası doldu ya da model geçici olarak düştü. Başka bir `tern-mcp/...` modeli seç. |
| `OpenCode sunucusu ... çalışmıyor` | Tern'de yeni oturum aç (sunucuyu o başlatır) ya da elle: `opencode serve --port 6274 --hostname 127.0.0.1` |

## Kaldırma

Şunları sil:

- `%USERPROFILE%\TernMCP`
- `%USERPROFILE%\.config\opencode\plugin\tern.js`
- `%USERPROFILE%\.omp\agent\extensions\opencode-link.js`

## Lisans

[MIT](LICENSE). Bu proje OpenCode'un ya da Tern'in resmî bir parçası değildir.
