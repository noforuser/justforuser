# justforuser (`jfu`)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/noforuser/justforuser)

**Cross-Stack Blast Radius, AST Structural Twins, Tamper-Evident Audit Logs & VS Code / MCP AI Integration**

`justforuser` çok katmanlı yazılım projelerinde kırılma etkisini, gizli AST kod ikizlerini ve mimari sözleşme hatalarını yakalayan; hem **Web arayüzü**, hem **CLI**, hem de **VS Code + Yapay Zeka (MCP)** içinde çalışan bir mühendislik platformudur.

---

## Temel Özellikler

1. **Çok Katmanlı Kırılma Analizi (Cross-Stack Blast Radius):** `.env` değişkenleri, SQL şeması, Python/Node Backend API uçları ve React/TS Frontend `fetch` çağrılarını tek grafikte birleştirir.
2. **AST Yapısal & Diller Arası İkiz Tespiti:** Değişken ve fonksiyon adlarını soyutlayıp AST iskeletini karşılaştırarak hem aynı dildeki hem farklı dillerdeki (`Python ↔ TypeScript`) kopya iş mantıklarını yakalar.
3. **Güvenli Kimlik Doğrulama & Kriptografik Loglar:**
   - `scrypt` parola hash'leme + sabit zamanlı (`hmac.compare_digest`) doğrulama + brute-force hız sınırı.
   - **GitHub & Google OAuth 2.0** giriş altyapısı (`GITHUB_CLIENT_ID` / `GOOGLE_CLIENT_ID`).
   - **VS Code Kişisel Erişim Anahtarları (`jfu_pat_...`):** Ham anahtar yalnızca bir kez gösterilir; veritabanında `SHA-256` özetiyle saklanır, VS Code tarafında işletim sistemi kasasında (`SecretStorage`) tutulur.
   - **Kurcalamaya Dayanıklı Hesap Logları (`HMAC-SHA256` Hash Zinciri):** Her denetim kaydı bir önceki kaydın kriptografik özetine (`prev_hash → entry_hash`) bağlanır; olası veritabanı müdahalelerini anında tespit eder.
4. **Otomatik Sistem Dili Algılama (`i18n`):** Bulunduğu tarayıcı veya VS Code sistem diline göre otomatik olarak **Türkçe** veya **English** açılır.
5. **VS Code Eklentisi & Yapay Zeka (MCP) Uyumu:**
   - `jfu mcp <klasör>` komutuyla standart **Model Context Protocol (JSON-RPC 2.0)** sunucusu olarak çalışır.
   - `vscode-ext/` eklentisi kurulduğunda satır üstü **CodeLens** uyarıları, **Problems** paneli entegrasyonu, gömülü harita paneli ve VS Code yerleşik yapay zekası için otomatik MCP/LM araç kaydı sağlar.

---

## Hızlı Kullanım

```powershell
cd C:\Users\Umut-PC\.gemini\antigravity\scratch\justforuser

# 1. Kimlik doğrulamalı canlı Web + API sunucusunu başlat:
.\.venv\Scripts\jfu.exe serve examples/demo-shop --port 8765

# 2. Terminalden tarama ve etki analizi:
.\.venv\Scripts\jfu.exe scan examples/demo-shop
.\.venv\Scripts\jfu.exe impact examples/demo-shop calculate_total

# 3. Yapay zeka ajanları için MCP sunucusu:
.\.venv\Scripts\jfu.exe mcp examples/demo-shop
```

### GitHub / Google OAuth 2.0 Aktifleştirme (Opsiyonel)
Sunucuyu başlatmadan önce ortam değişkenlerini tanımladığınızda giriş ekranındaki OAuth butonları otomatik aktifleşir:
```powershell
$env:GITHUB_CLIENT_ID="..."
$env:GITHUB_CLIENT_SECRET="..."
$env:GOOGLE_CLIENT_ID="..."
$env:GOOGLE_CLIENT_SECRET="..."
```

### VS Code Eklentisini Geliştirici Modunda Açma
1. VS Code'da `vscode-ext` klasörünü açıp **F5** tuşuna basın (*Run Extension*).
2. Web arayüzündeki **Hesap & Loglar** sekmesinden bir `jfu_pat_...` anahtarı üretin.
3. VS Code Komut Paleti'nden (`Ctrl+Shift+P`) **`justforuser: Sign In`** komutunu çalıştırıp anahtarı yapıştırın.
