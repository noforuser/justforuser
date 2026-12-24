import type { Affected, GClone, GNode, GWarning, LangPref, Locale } from "./types";

export function detectSystemLocale(): Locale {
  const hostLang =
    window.__JFU_VSCODE_LOCALE__ ||
    (typeof navigator !== "undefined" ? navigator.language || navigator.languages?.[0] : "en") ||
    "en";
  return hostLang.toLowerCase().startsWith("tr") ? "tr" : "en";
}

export function resolveLocale(pref: LangPref): Locale {
  if (pref === "tr" || pref === "en") return pref;
  return detectSystemLocale();
}

export type CategoryColorKey = "frontend" | "route" | "backend" | "database" | "config" | "twin";
export type CategoryColors = Record<CategoryColorKey, string>;

export const CATEGORY_COLOR_KEYS: readonly CategoryColorKey[] = [
  "frontend",
  "route",
  "backend",
  "database",
  "config",
  "twin",
];

export const DEFAULT_CATEGORY_COLORS: CategoryColors = {
  frontend: "#5299e5",
  route: "#2fb39f",
  backend: "#d4845a",
  database: "#53b365",
  config: "#d4a74a",
  twin: "#e5534b",
};

const COLOR_STORAGE_KEY = "jfu_category_colors";
const HEX_COLOR = /^#[0-9a-f]{6}$/i;

/** Keep only valid #rrggbb values; anything else falls back to the default. */
function sanitizeColors(raw: unknown): CategoryColors {
  const out: CategoryColors = { ...DEFAULT_CATEGORY_COLORS };
  if (!raw || typeof raw !== "object") return out;
  for (const key of CATEGORY_COLOR_KEYS) {
    const value = (raw as Record<string, unknown>)[key];
    if (typeof value === "string" && HEX_COLOR.test(value)) out[key] = value.toLowerCase();
  }
  return out;
}

export function loadCategoryColors(): CategoryColors {
  try {
    return sanitizeColors(JSON.parse(localStorage.getItem(COLOR_STORAGE_KEY) ?? "null"));
  } catch {
    return { ...DEFAULT_CATEGORY_COLORS };
  }
}

export function saveCategoryColors(c: CategoryColors): void {
  try {
    localStorage.setItem(COLOR_STORAGE_KEY, JSON.stringify(sanitizeColors(c)));
  } catch {
    // storage unavailable: colors still apply for this session
  }
}

export function applyCategoryCssVars(c: CategoryColors): void {
  const safe = sanitizeColors(c);
  for (const key of CATEGORY_COLOR_KEYS) {
    document.documentElement.style.setProperty(`--cat-${key}`, safe[key]);
  }
}

/** Blend two #rrggbb colors; `weight` is the share of `a`. */
export function mixHex(a: string, b: string, weight: number): string {
  const channel = (hex: string, i: number) => parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16);
  const mixed = [0, 1, 2].map((i) =>
    Math.round(channel(a, i) * weight + channel(b, i) * (1 - weight))
      .toString(16)
      .padStart(2, "0"),
  );
  return `#${mixed.join("")}`;
}

const STRINGS = {
  tr: {
    navMap: "Mimari Harita",
    navSimulator: "Kırılma Simülatörü",
    navEditor: "Kod Editörü",
    navTwins: "Kod İkizleri",
    navAudit: "Denetim Raporu",
    navSecurity: "Hesap & Loglar",
    navAccount: "Hesap & Anahtarlar",
    rescan: "Yeniden Tara",
    scanning: "Taranıyor…",
    switchFolderTitle: "Taranan Klasörü Değiştir",
    folderPlaceholder: "C:\\projeler\\uygulamam gibi tam klasör yolu…",
    openBtn: "Aç",
    searchPlaceholder: "Fonksiyon, endpoint, tablo veya .env ara…",
    subLayers: "Katmanlar",
    subFindings: "Bulgular",
    subTwins: "İkizler",
    subHotspots: "Darboğaz",
    inspectArrow: "İncele →",
    compareBtn: "Kıyasla",
    compareSideBySide: "Yan Yana Karşılaştır →",
    dependentsSuffix: "bağımlı",
    hotspotsCaption: "En çok bileşenin doğrudan veya dolaylı bağımlı olduğu merkezi noktalar:",
    noWarnings: "Taranan projede mimari uyarı bulunmadı.",
    noTwins: "Yapısal kod ikizi tespit edilmedi.",
    clearSelection: "Seçimi Kapat",
    tabImpact: "Etki & Yayılım",
    tabSource: "Kaynak Kodu",
    linesLabel: "satır",
    noSource: "Bu düğüm için doğrudan dosya satırı bulunmuyor.",
    affectedWord: "etkilenen",
    layersWord: "katman",
    twinsWord: "ikiz",
    forgottenTwinsTitle: "Unutulmaya Açık Kod İkizleri",
    forgottenTwinsDesc:
      "Aşağıdaki fonksiyonlar farklı isim veya dilde yazılmış olsa da aynı AST işlem iskeletine sahip. Burada yapacağınız kural değişikliğini ikizlere uygulamazsanız tutarsız davranış oluşur:",
    noDependents: "Taranan kod tabanında bu bileşene doğrudan bağımlı üst düğüm tespit edilmedi.",
    stepSuffix: ". adım",
    guideEyebrow: "SİSTEM REHBERİ",
    guideTitle: "Çok Katmanlı Etki & İkiz Denetçisi",
    guideBody:
      "Haritadaki veya sol listedeki herhangi bir bileşene tıkladığınızda, bu noktada yapılacak bir değişikliğin Veritabanı → Backend → API → Frontend hattında nereleri kıracağını ve başka dosyalardaki unutulmuş AST ikizlerini burada görürsünüz.",
    quickScenarios: "Tek Tıkla Örnek Senaryolar",
    sc1Tag: "Senaryo 1 · İkiz & Etki",
    sc1Title: "İş kuralı değişirse neresi etkilenir?",
    sc1Body: "Fonksiyona bağımlı API uçlarını ve farklı isimle/dille yazılmış gizli ikiz kopyalarını gösterir.",
    sc2Tag: "Senaryo 2 · Şema Değişikliği",
    sc2Title: (col: string) => `SQL sütunu (${col}) değişirse?`,
    sc2Body: "Veritabanından Backend sorgusuna ve React arayüz bileşenine kadar uzanan zinciri izler.",
    sc3Tag: "Senaryo 3 · Ortam Ayarı",
    sc3Title: (env: string) => `.env değişkeni (${env}) nereleri etkiler?`,
    sc3Body: "Bu yapılandırma anahtarına bağımlı tüm servis ve sorgu katmanlarını listeler.",
    layerSummaryTitle: "Mimari Katman Özeti",
    itemsSuffix: "öğe",
    openFullAudit: "Tüm Mimari Denetim Raporunu Aç →",
    layoutBlueprint: "Katmanlı Şema",
    layoutForce: "Ağ",
    fitAll: "Tüm Şemayı Sığdır",
    zoomIn: "Yakınlaştır",
    zoomOut: "Uzaklaştır",
    httpEdge: "HTTP",
    twinEdge: "İkiz",
    tierFrontend: "FRONTEND İSTEMCİ",
    tierApi: "API SÖZLEŞMESİ (ENDPOINT)",
    tierBackend: "BACKEND İŞ MANTIĞI",
    tierDb: "VERİTABANI ŞEMASI (SQL)",
    tierConfig: "ORTAM (.ENV)",
    simPickTarget: "Değiştirilecek Hedefi Seçin",
    simAll: "Tümü",
    simEyebrow: "DEĞİŞİKLİK ETKİ SİMÜLASYONU",
    showInMap: "Haritada Göster →",
    selectInMap: "Haritada Seç →",
    simTwinsHead: "Dikkat: Eşzamanlı Güncellenmesi Gereken Kod İkizleri",
    wavesTitle: "Yayılım Dalgaları (Adım Adım Kırılma Zinciri)",
    waveLabel: (d: number) => `${d}. Dalga`,
    componentsCount: (n: number) => `${n} bileşen`,
    twinsListTitle: "Tespit Edilen AST İkizleri",
    twinsListSub: "Değişken ve fonksiyon adları silinip yalnızca kontrol akışı (döngü, koşul, operatörler) karşılaştırıldı.",
    refactorEyebrow: "REFAKTÖR ÖNERİSİ",
    auditEyebrow: "MİMARİ SAĞLIK VE SÖZLEŞME DENETİMİ",
    auditTitle: "Sistem Bütünlük Raporu",
    auditSub: "Katmanlar arası kırık sözleşmeler, eksik ortam değişkenleri, yapısal kod kopyaları ve merkezi darboğazlar.",
    openTwinsStudio: (n: number) => `${n} Yapısal İkizi Stüdyoda Aç →`,
    findingsHeading: "Mimari Bulgular ve Çözüm Rehberi",
    colWhat: "Tespit Edilen Durum",
    colWhy: "Neden Önemli?",
    colFix: "Nasıl Düzeltilir?",
    hotspotsHeading: "Merkezi Bağımlılık Darboğazları (Hotspots)",
    hotspotsSub: "En fazla üst bileşenin bağımlı olduğu düğümler. Bu noktalardaki değişiklikler geniş kapsamlı test gerektirir.",
    // Category colors
    colorsTitle: "Kategori Renkleri",
    colorsHint: "Harita, lejant, kenar çubuğu ve denetçide anında uygulanır.",
    colorsReset: "Sıfırla",
    colorsResetAll: "Varsayılanlara Sıfırla",
    colorsCustomize: "Rengi özelleştir",
    catFrontend: "Frontend",
    catRoute: "API / HTTP",
    catBackend: "Backend",
    catDatabase: "Veritabanı",
    catConfig: "Ortam (.env)",
    catTwin: "Kod İkizleri",
    // About & License
    aboutTitle: "Hakkında & Lisans",
    aboutClose: "Kapat",
    aboutDesktopEdition: "Masaüstü Sürümü",
    aboutWebEdition: "Web Sürümü",
    aboutTabLicense: "Yazılım Lisansı (MIT)",
    aboutTabNotices: "Açık Kaynak Bildirimleri",
    aboutLoading: "Yükleniyor…",
    aboutNoticesOffline: "Üçüncü taraf listesi canlı sunucuda görüntülenir; ayrıca THIRD_PARTY_NOTICES.txt dosyasında yer alır.",
    aboutColName: "Bileşen",
    aboutColLicense: "Lisans",
    aboutColRole: "Görevi",
    browseFolder: "Klasör Seç…",
    browseFolderError: "Klasör seçme penceresi açılamadı.",
    importBtn: "İçe Aktar",
    importProjectBtn: "Proje İçe Aktar",
    closeProjectBtn: "Projeyi Kapat",
    emptyEyebrow: "TEMİZ ÇALIŞMA ALANI",
    emptyTitle: "Projenizi İçe Aktarın",
    emptySubtitle:
      "Çalışma alanı hazır. Mimari katmanları ayırmak, kırılma simülasyonu çalıştırmak ve AST kod ikizlerini bulmak için bir proje içe aktarın.",
    importFolderCardTitle: "Bilgisayardan Klasör Seç",
    importFolderCardSub: "Windows Gezgini penceresiyle yerel proje klasörünü doğrudan seçip açın",
    importZipCardTitle: ".ZIP Arşivi İçe Aktar",
    importZipCardSub: "Sıkıştırılmış proje dosyasını (.zip) bilgisayarınızdan yükleyip analiz edin",
    importPathLabel: "Klasör Yolu ile İçe Aktar",
    importGithubLabel: "GitHub Bağlantısı ile İçe Aktar",
    importModalTitle: "Proje İçe Aktar",
    openInEditorBtn: "Editörde Düzenle ✎",
    editorFilesTitle: "Proje Dosyaları",
    editorFilterPlaceholder: "Dosya veya klasör filtrele…",
    editorSaveBtn: "Dosyaya Kaydet",
    editorSavingBtn: "Kaydediliyor…",
    editorRevertBtn: "Geri Al",
    editorModifiedTag: "Değiştirildi",
    editorSavedToast: "Dosyaya kaydedildi ve analiz güncellendi.",
    editorReadonlyNote: "Canlı demo modunda dosya kaydetme devre dışıdır.",
    editorTabFileIssues: "Bu Dosyadaki Hatalar",
    editorTabAllIssues: "Tüm Proje Hataları",
    editorNoFileIssues: "Bu dosyada sözdizimi hatası veya mimari bulgu yok.",
    editorNoProjectIssues: "Projede tespit edilen hata veya bulgu bulunmuyor.",
    welcomeTitle: "justforuser'a hoş geldiniz",
    welcomeBody: "Bu yazılım MIT Lisansı ile sunulur ve “olduğu gibi”, garanti verilmeden sağlanır.",
    welcomeView: "Lisansı Görüntüle",
    welcomeAccept: "Kabul Et ve Devam Et",
    // Auth & Security
    authWelcomeCreate: "İlk Yönetici Hesabını Oluştur",
    authWelcomeLogin: "Hesabınıza Giriş Yapın",
    authSubCreate: "Sunucu ilk kez başlatıldı. Analiz verilerini ve denetim loglarını korumak için yerel bir hesap oluşturun.",
    authSubLogin: "Web arayüzü, VS Code eklentisi ve güvenlik loglarına erişmek için kimliğinizi doğrulayın.",
    tabSignIn: "Giriş Yap",
    tabRegister: "Kayıt Ol",
    labelEmail: "E-posta Adresi",
    labelUsername: "Kullanıcı Adı",
    labelIdentifier: "E-posta veya Kullanıcı Adı",
    labelPassword: "Şifre (en az 8 karakter)",
    btnLogin: "Giriş Yap",
    btnRegister: "Hesap Oluştur",
    demoPreviewBtn: "Demo Hesabıyla Tek Tıkla Önizle",
    demoPreviewHint: "Kayıt olmadan örnek projelerin mimari haritasını, kırılma simülatörünü ve AST kod ikizlerini inceleyin.",
    demoSandboxNote: "Canlı Demo Modu: Güvenlik amacıyla yalnızca yerleşik örnek depolar taranabilir.",
    oauthDivider: "veya OAuth 2.0 ile devam et",
    oauthGithub: "GitHub ile Giriş",
    oauthGoogle: "Google ile Giriş",
    oauthNotConfigured: "Sunucuda GITHUB_CLIENT_ID / GOOGLE_CLIENT_ID ortam değişkenleri henüz tanımlı değil.",
    langAuto: "Sistem Dili (Otomatik)",
    secTitle: "Hesap, Erişim Anahtarları & Güvenlik Logları",
    secSub: "VS Code / CLI kişisel erişim anahtarlarını yönetin ve kriptografik hash-zincirli denetim kayıtlarını doğrulayın.",
    signOut: "Çıkış Yap",
    patSectionTitle: "VS Code & Yapay Zeka Erişim Anahtarları (PAT)",
    patSectionDesc: "VS Code eklentisinde «justforuser: Sign In» komutunu çalıştırdığınızda buraya ürettiğiniz anahtarı yapıştırın. Anahtar yalnızca bir kez gösterilir ve veritabanında SHA-256 özetiyle saklanır.",
    patPlaceholder: "Anahtar etiketi (ör. VS Code Dizüstü)…",
    patCreateBtn: "Yeni Anahtar Üret",
    patCopyNotice: "Bu anahtarı şimdi kopyalayın — güvenlik nedeniyle tekrar gösterilmeyecektir:",
    patCopyBtn: "Kopyala",
    patCopied: "Kopyalandı",
    patRevoke: "İptal Et",
    patRevoked: "İptal Edildi",
    patNeverUsed: "Henüz kullanılmadı",
    auditChainTitle: "Kurcalamaya Dayanıklı Hesap & Denetim Logları (HMAC-SHA256 Zinciri)",
    chainValid: (n: number) => `DOĞRULANDI · ${n} kayıt kriptografik olarak bütünlüklü`,
    chainBroken: (id: number) => `UYARI · #${id} numaralı kayıtta zincir bozulması tespit edildi!`,
    refreshLogs: "Logları Yenile",
    langPrefLabel: "Dil Tercihi",
  },
  en: {
    navMap: "Architecture Map",
    navSimulator: "Blast Simulator",
    navEditor: "Code Editor",
    navTwins: "Code Twins",
    navAudit: "Audit Report",
    navSecurity: "Account & Logs",
    navAccount: "Account & Tokens",
    rescan: "Rescan",
    scanning: "Scanning…",
    switchFolderTitle: "Switch Analyzed Directory",
    folderPlaceholder: "Full directory path, e.g. C:\\projects\\my-app…",
    openBtn: "Open",
    searchPlaceholder: "Search function, endpoint, table, or .env…",
    subLayers: "Layers",
    subFindings: "Findings",
    subTwins: "Twins",
    subHotspots: "Hotspots",
    inspectArrow: "Inspect →",
    compareBtn: "Compare",
    compareSideBySide: "Compare Side-by-Side →",
    dependentsSuffix: "dependents",
    hotspotsCaption: "Central nodes that the highest number of components directly or transitively depend on:",
    noWarnings: "No architectural warnings detected in this project.",
    noTwins: "No structural AST twins detected.",
    clearSelection: "Clear",
    tabImpact: "Impact & Chain",
    tabSource: "Source Code",
    linesLabel: "lines",
    noSource: "No direct file line range available for this node.",
    affectedWord: "affected",
    layersWord: "layers",
    twinsWord: "twins",
    forgottenTwinsTitle: "Forgotten Structural Twins",
    forgottenTwinsDesc:
      "These functions share the same normalized AST skeleton despite different names or languages. Updating logic here without updating its twins introduces silent drift:",
    noDependents: "No upstream components in the scanned codebase depend on this node.",
    stepSuffix: " hop",
    guideEyebrow: "SYSTEM GUIDE",
    guideTitle: "Cross-Stack Blast Radius & Twin Inspector",
    guideBody:
      "Select any node on the blueprint or left explorer to trace what will break across Database → Backend → API → Frontend, alongside structurally identical AST twins.",
    quickScenarios: "One-Click Walkthrough Scenarios",
    sc1Tag: "Scenario 1 · Twins & Impact",
    sc1Title: "What breaks if business logic changes?",
    sc1Body: "Highlights dependent API endpoints and hidden structural clones written under different names or languages.",
    sc2Tag: "Scenario 2 · Schema Change",
    sc2Title: (col: string) => `What if SQL column (${col}) changes?`,
    sc2Body: "Traces propagation from the SQL table through backend queries all the way to React UI components.",
    sc3Tag: "Scenario 3 · Environment Config",
    sc3Title: (env: string) => `Where does .env key (${env}) propagate?`,
    sc3Body: "Lists every service, connection helper, and endpoint relying on this configuration variable.",
    layerSummaryTitle: "Architectural Layer Summary",
    itemsSuffix: "items",
    openFullAudit: "Open Full Architectural Audit Report →",
    layoutBlueprint: "Layered Blueprint",
    layoutForce: "Network",
    fitAll: "Fit Blueprint",
    zoomIn: "Zoom In",
    zoomOut: "Zoom Out",
    httpEdge: "HTTP",
    twinEdge: "Twin",
    tierFrontend: "FRONTEND CLIENT",
    tierApi: "API CONTRACT (ENDPOINTS)",
    tierBackend: "BACKEND LOGIC",
    tierDb: "DATABASE SCHEMA (SQL)",
    tierConfig: "ENVIRONMENT (.ENV)",
    simPickTarget: "Select Target to Modify",
    simAll: "All",
    simEyebrow: "CHANGE IMPACT SIMULATION",
    showInMap: "Show on Map →",
    selectInMap: "Select on Map →",
    simTwinsHead: "Warning: Structural Code Twins Require Synchronized Updates",
    wavesTitle: "Propagation Waves (Step-by-Step Blast Chain)",
    waveLabel: (d: number) => `Wave ${d}`,
    componentsCount: (n: number) => `${n} nodes`,
    twinsListTitle: "Detected AST Twins",
    twinsListSub: "Identifiers and function names were stripped; control-flow and operator AST skeletons were compared.",
    refactorEyebrow: "REFACTORING ADVICE",
    auditEyebrow: "ARCHITECTURAL HEALTH & CONTRACT AUDIT",
    auditTitle: "System Integrity Report",
    auditSub: "Cross-layer contract mismatches, missing environment variables, structural code clones, and central bottlenecks.",
    openTwinsStudio: (n: number) => `Open ${n} Structural Twins in Studio →`,
    findingsHeading: "Architectural Findings & Remediation Guide",
    colWhat: "Detected Condition",
    colWhy: "Why It Matters",
    colFix: "How to Fix",
    hotspotsHeading: "Central Dependency Bottlenecks (Hotspots)",
    hotspotsSub: "Nodes with the largest blast radius. Changes here warrant thorough regression testing.",
    // Category colors
    colorsTitle: "Category Colors",
    colorsHint: "Applies instantly to the map, legend, sidebar, and inspector.",
    colorsReset: "Reset",
    colorsResetAll: "Reset All to Defaults",
    colorsCustomize: "Customize color",
    catFrontend: "Frontend",
    catRoute: "API / HTTP",
    catBackend: "Backend",
    catDatabase: "Database",
    catConfig: "Config (.env)",
    catTwin: "Code Twins",
    // About & License
    aboutTitle: "About & License",
    aboutClose: "Close",
    aboutDesktopEdition: "Desktop Edition",
    aboutWebEdition: "Web Edition",
    aboutTabLicense: "Software License (MIT)",
    aboutTabNotices: "Open-Source Notices",
    aboutLoading: "Loading…",
    aboutNoticesOffline: "The third-party list is shown on a live server and is also included in THIRD_PARTY_NOTICES.txt.",
    aboutColName: "Component",
    aboutColLicense: "License",
    aboutColRole: "Role",
    browseFolder: "Browse Folder…",
    browseFolderError: "Could not open the folder picker.",
    importBtn: "Import",
    importProjectBtn: "Import Project",
    closeProjectBtn: "Close Project",
    emptyEyebrow: "CLEAN WORKSPACE",
    emptyTitle: "Import Your Project",
    emptySubtitle:
      "Workspace is ready. Import a project folder, .zip archive, or GitHub URL to map architectural layers, simulate blast radius, and detect AST twins.",
    importFolderCardTitle: "Select Folder from PC",
    importFolderCardSub: "Pick any local project directory directly via the native OS folder dialog",
    importZipCardTitle: "Import .ZIP Archive",
    importZipCardSub: "Select and analyze a compressed project archive (.zip) from your computer",
    importPathLabel: "Import by Directory Path",
    importGithubLabel: "Import from GitHub URL",
    importModalTitle: "Import Project",
    openInEditorBtn: "Edit in Studio ✎",
    editorFilesTitle: "Project Files",
    editorFilterPlaceholder: "Filter files or directories…",
    editorSaveBtn: "Save to File",
    editorSavingBtn: "Saving…",
    editorRevertBtn: "Revert",
    editorModifiedTag: "Modified",
    editorSavedToast: "Saved to disk and re-analyzed.",
    editorReadonlyNote: "Saving files is disabled in public demo mode.",
    editorTabFileIssues: "File Issues",
    editorTabAllIssues: "All Project Issues",
    editorNoFileIssues: "No syntax errors or architectural findings in this file.",
    editorNoProjectIssues: "No issues or findings detected across this project.",
    welcomeTitle: "Welcome to justforuser",
    welcomeBody: "This software is released under the MIT License and is provided “as is”, without warranty.",
    welcomeView: "View License",
    welcomeAccept: "Accept & Continue",
    // Auth & Security
    authWelcomeCreate: "Create Initial Administrator Account",
    authWelcomeLogin: "Sign In to justforuser",
    authSubCreate: "First launch detected. Create a local account to secure project analyses, VS Code access, and audit logs.",
    authSubLogin: "Authenticate to access the architecture map, VS Code integration tokens, and tamper-evident audit logs.",
    tabSignIn: "Sign In",
    tabRegister: "Create Account",
    labelEmail: "Email Address",
    labelUsername: "Username",
    labelIdentifier: "Email or Username",
    labelPassword: "Password (min. 8 characters)",
    btnLogin: "Sign In",
    btnRegister: "Create Account",
    demoPreviewBtn: "One-Click Reviewer Demo Access",
    demoPreviewHint: "Explore bundled repositories, blast radius maps, and AST structural twins instantly without registration.",
    demoSandboxNote: "Public Demo Mode: Directory scanning is sandboxed to bundled sample repositories.",
    oauthDivider: "or continue with OAuth 2.0",
    oauthGithub: "Continue with GitHub",
    oauthGoogle: "Continue with Google",
    oauthNotConfigured: "GITHUB_CLIENT_ID / GOOGLE_CLIENT_ID environment variables are not configured on the server yet.",
    langAuto: "System Default (Auto)",
    secTitle: "Account, Access Tokens & Security Audit Logs",
    secSub: "Manage VS Code / CLI Personal Access Tokens and verify the cryptographic HMAC-SHA256 audit log chain.",
    signOut: "Sign Out",
    patSectionTitle: "VS Code & AI Personal Access Tokens (PAT)",
    patSectionDesc: "Generate a token here and paste it when running «justforuser: Sign In» inside VS Code. Raw tokens are shown once and stored as SHA-256 digests.",
    patPlaceholder: "Token label (e.g. VS Code Workstation)…",
    patCreateBtn: "Generate Token",
    patCopyNotice: "Copy this token now — for security reasons it will never be displayed again:",
    patCopyBtn: "Copy",
    patCopied: "Copied",
    patRevoke: "Revoke",
    patRevoked: "Revoked",
    patNeverUsed: "Never used",
    auditChainTitle: "Tamper-Evident Account & Audit Logs (HMAC-SHA256 Chain)",
    chainValid: (n: number) => `VERIFIED · ${n} log entries cryptographically intact`,
    chainBroken: (id: number) => `TAMPER ALERT · Hash chain broken at entry #${id}!`,
    refreshLogs: "Refresh Logs",
    langPrefLabel: "Language Preference",
  },
} as const;

export type Dict = (typeof STRINGS)["tr"] | (typeof STRINGS)["en"];

export function t(locale: Locale) {
  return STRINGS[locale];
}

export function getLayerMeta(locale: Locale, colors: CategoryColors = DEFAULT_CATEGORY_COLORS) {
  if (locale === "tr") {
    return {
      config: {
        label: "Ortam & Yapılandırma",
        short: "Ortam (.env)",
        color: colors.config,
        desc: ".env ve Docker Compose üzerinde tanımlanan bağlantı adresleri, anahtarlar ve sabit oranlar.",
      },
      database: {
        label: "Veritabanı Şeması",
        short: "Veritabanı",
        color: colors.database,
        desc: "SQL şemasındaki tablolar ve sütunlar. Buradaki bir isim veya tip değişikliği üst katmanlara yayılır.",
      },
      backend: {
        label: "Sunucu & API Katmanı",
        short: "Backend",
        color: colors.backend,
        desc: "İş kuralları, veritabanı sorguları ve dışarıya açılan HTTP API uç noktaları (endpoint).",
      },
      frontend: {
        label: "İstemci Arayüzü",
        short: "Frontend",
        color: colors.frontend,
        desc: "Tarayıcıda çalışan bileşenler, API istemci fonksiyonları ve kullanıcı etkileşim mantığı.",
      },
    };
  }
  return {
    config: {
      label: "Environment & Config",
      short: "Config (.env)",
      color: colors.config,
      desc: "Connection URLs, secrets, and runtime constants defined across .env and Docker Compose files.",
    },
    database: {
      label: "Database Schema",
      short: "Database",
      color: colors.database,
      desc: "SQL tables and columns. Renaming or altering columns ripples upward into queries and UI fields.",
    },
    backend: {
      label: "Backend & API Layer",
      short: "Backend",
      color: colors.backend,
      desc: "Server business rules, SQL queries, and exposed HTTP API routes.",
    },
    frontend: {
      label: "Frontend Client",
      short: "Frontend",
      color: colors.frontend,
      desc: "Browser UI components, API client wrappers, and interactive state logic.",
    },
  };
}

export function getKindMeta(locale: Locale): Record<string, { label: string; singular: string; badge: string }> {
  if (locale === "tr") {
    return {
      func: { label: "Fonksiyonlar", singular: "Fonksiyon", badge: "FN" },
      route: { label: "API Uçları", singular: "API Endpoint", badge: "API" },
      table: { label: "Tablolar", singular: "SQL Tablosu", badge: "TBL" },
      column: { label: "Sütunlar", singular: "Tablo Sütunu", badge: "COL" },
      env: { label: "Ortam Değişkenleri", singular: "Ortam Değişkeni", badge: "ENV" },
      file: { label: "Dosyalar", singular: "Kaynak Dosya", badge: "FILE" },
      http_call: { label: "HTTP Çağrıları", singular: "HTTP Çağrısı", badge: "HTTP" },
    };
  }
  return {
    func: { label: "Functions", singular: "Function", badge: "FN" },
    route: { label: "API Routes", singular: "API Endpoint", badge: "API" },
    table: { label: "Tables", singular: "SQL Table", badge: "TBL" },
    column: { label: "Columns", singular: "Table Column", badge: "COL" },
    env: { label: "Env Vars", singular: "Env Variable", badge: "ENV" },
    file: { label: "Files", singular: "Source File", badge: "FILE" },
    http_call: { label: "HTTP Calls", singular: "HTTP Call", badge: "HTTP" },
  };
}

export function getSeverityLabel(locale: Locale, sev: string): string {
  if (locale === "tr") {
    return sev === "high" ? "Kritik" : sev === "medium" ? "Orta" : "Bilgi";
  }
  return sev === "high" ? "Critical" : sev === "medium" ? "Medium" : "Low";
}

export function getRiskMeta(locale: Locale, risk: "low" | "medium" | "high") {
  if (locale === "tr") {
    const map = {
      high: {
        label: "Yüksek Kırılma Riski",
        summary: "Bu bileşen birden fazla katmanı etkiliyor veya başka dosyalarda unutulmaya açık yapısal ikizleri bulunuyor.",
      },
      medium: {
        label: "Orta Kırılma Riski",
        summary: "Değişiklik doğrudan bağımlı fonksiyon veya uç noktaları etkileyecektir; bağlantılı noktaları kontrol edin.",
      },
      low: {
        label: "Düşük / İzole Etki",
        summary: "Bu bileşene bağımlı çok az nokta var; değişiklik yerel kapsamda kalıyor.",
      },
    };
    return map[risk];
  }
  const map = {
    high: {
      label: "High Blast Risk",
      summary: "This component impacts multiple architectural layers or has structural AST twins elsewhere that may be forgotten.",
    },
    medium: {
      label: "Moderate Blast Risk",
      summary: "Changes here propagate to dependent callers or endpoints; review linked nodes before modifying.",
    },
    low: {
      label: "Low / Isolated Impact",
      summary: "Very few upstream dependents rely on this node; changes remain localized.",
    },
  };
  return map[risk];
}

export function explainEdge(locale: Locale, a: Affected, targetLabel: string, fromNode?: GNode, selfNode?: GNode): string {
  const from = fromNode?.label ?? targetLabel;
  if (locale === "tr") {
    switch (a.via) {
      case "calls":
        return `«${from}» fonksiyonunu doğrudan çağırıyor; imza veya dönüş değeri değişirse etkilenir.`;
      case "uses":
        return `«${from}» sembolünü modül düzeyinde içe aktarıyor (import).`;
      case "imports":
        return `«${from}» dosyasını doğrudan import ediyor.`;
      case "handled_by":
        return `Bu HTTP uç noktası gelen istekleri «${from}» fonksiyonuyla işliyor.`;
      case "requests":
        return `İstemci tarafında «${from}» adresine ağ isteği (fetch/HTTP) gönderiyor.`;
      case "reads_env":
        return `Çalışma anında «${from}» ortam değişkenini okuyor; eksik veya hatalı değer davranışı bozar.`;
      case "defines":
        return `«${from}» tanımını barındıran kaynak şema / yapılandırma dosyası.`;
      case "queries":
        return `SQL sorgusu içinde «${from}» tablosunu okuyor veya güncelliyor.`;
      case "uses_column":
        return `SQL sorgusunda «${from}» sütununa doğrudan başvuruyor; sütun adı değişirse sorgu hata verir.`;
      case "field_use":
        return `API yanıtındaki JSON nesnesinden «${from.split(".").pop()}» alanını okuyup arayüzde kullanıyor (${selfNode?.file ?? ""}).`;
      default:
        return `«${from}» bileşenine bağımlı.`;
    }
  }
  switch (a.via) {
    case "calls":
      return `Directly calls «${from}»; signature or return-value changes will break this caller.`;
    case "uses":
      return `Imports symbol «${from}» at module scope.`;
    case "imports":
      return `Directly imports file «${from}».`;
    case "handled_by":
      return `HTTP endpoint routed to handler «${from}».`;
    case "requests":
      return `Sends client network request (fetch/HTTP) to «${from}».`;
    case "reads_env":
      return `Reads environment variable «${from}» at runtime.`;
    case "defines":
      return `Schema or configuration file defining «${from}».`;
    case "queries":
      return `Executes SQL query referencing table «${from}».`;
    case "uses_column":
      return `Selects or writes SQL column «${from}»; renaming breaks the query.`;
    case "field_use":
      return `Reads JSON property «${from.split(".").pop()}» from the API response in UI (${selfNode?.file ?? ""}).`;
    default:
      return `Depends on «${from}».`;
  }
}

export function explainWarning(locale: Locale, w: GWarning) {
  if (locale === "tr") {
    switch (w.kind) {
      case "missing_endpoint": {
        const m = w.message.match(/^([^ ]+) calls ([A-Z]+ [^ ]+)/);
        const loc = m?.[1] ?? "İstemci kodu";
        const ep = m?.[2] ?? "ilgili API ucu";
        return {
          title: `Karşılıksız API Çağrısı: ${ep}`,
          what: `${loc} konumundan sunucuya «${ep}» isteği gönderiliyor, ancak backend kodunda bu adresi karşılayan bir route yok.`,
          why: "Kullanıcı bu aksiyonu tetiklediğinde istek çalışma anında 404 veya 405 hatasıyla başarısız olur.",
          fix: "Backend'de eksik HTTP route'unu tanımlayın ya da istemcideki geçersiz çağrıyı temizleyin.",
        };
      }
      case "undefined_env": {
        const m = w.message.match(/variable ([A-Za-z0-9_]+)/);
        const key = m?.[1] ?? "Ortam değişkeni";
        return {
          title: `Tanımsız Ortam Değişkeni: ${key}`,
          what: `Kod içinde «${key}» okunuyor ancak taranan hiçbir .env dosyasında bu anahtar tanımlı değil.`,
          why: "Yeni bir ortamda uygulama boş (undefined/None) değer yüzünden bağlantı hatası üretebilir.",
          fix: `.env dosyasına «${key}=...» satırını ekleyin.`,
        };
      }
      case "unused_env": {
        const m = w.message.match(/^([A-Za-z0-9_]+) is defined in ([^ ]+)/);
        const key = m?.[1] ?? "Değişken";
        const file = m?.[2] ?? ".env";
        return {
          title: `Kullanılmayan Ortam Değişkeni: ${key}`,
          what: `«${key}» anahtarı ${file} içinde tanımlanmış fakat taranan kaynak kodda okunmuyor.`,
          why: "Eski entegrasyonlardan kalan ölü ayarlar yapılandırma karmaşası yaratır.",
          fix: "Gerekmiyorsa .env dosyasından kaldırın; gerekiyorsa koddaki anahtar adını doğrulayın.",
        };
      }
      case "unused_route": {
        const m = w.message.match(/Route ([A-Z]+ [^ ]+)/);
        const ep = m?.[1] ?? "Endpoint";
        return {
          title: `İstemcide Çağrılmayan Endpoint: ${ep}`,
          what: `Backend «${ep}» ucunu açıyor ancak taranan frontend kodunda buraya istek bulunamadı.`,
          why: "Harici servis/CLI için değilse unutulmuş bir API yüzeyi oluşturur.",
          fix: "Dış entegrasyon içinse koruyun, aksi halde kullanılmayan route'u kaldırın.",
        };
      }
      case "circular_import":
        return {
          title: "Döngüsel Bağımlılık (Circular Import)",
          what: w.message.replace("Circular import: ", "Döngü zinciri: "),
          why: "Modüller birbirini karşılıklı import ettiğinde başlatma sırası hataları oluşur.",
          fix: "Ortak tipleri veya yardımcıları üçüncü bir bağımsız modüle taşıyın.",
        };
      default:
        return {
          title: w.kind.replace(/_/g, " "),
          what: w.message,
          why: "Statik analiz sırasında katman uyumsuzluğu tespit edildi.",
          fix: "İlgili dosyayı inceleyip sözleşmeyi doğrulayın.",
        };
    }
  }

  switch (w.kind) {
    case "missing_endpoint": {
      const m = w.message.match(/^([^ ]+) calls ([A-Z]+ [^ ]+)/);
      const ep = m?.[2] ?? "endpoint";
      return {
        title: `Unmatched API Call: ${ep}`,
        what: w.message,
        why: "Triggering this client call at runtime will fail with 404 Not Found or 405 Method Not Allowed.",
        fix: "Implement the missing route handler on the backend or remove the stale client call.",
      };
    }
    case "undefined_env": {
      const m = w.message.match(/variable ([A-Za-z0-9_]+)/);
      const key = m?.[1] ?? "Variable";
      return {
        title: `Undefined Environment Variable: ${key}`,
        what: w.message,
        why: "Fresh deployments may fail or construct malformed URLs when this variable evaluates to undefined/None.",
        fix: `Define «${key}=...» in your .env / .env.example configuration.`,
      };
    }
    case "unused_env": {
      const m = w.message.match(/^([A-Za-z0-9_]+)/);
      const key = m?.[1] ?? "Variable";
      return {
        title: `Unused Environment Variable: ${key}`,
        what: w.message,
        why: "Stale configuration keys clutter deployment secrets or mask typos in variable names.",
        fix: "Remove the unused key from .env or verify the identifier read in code.",
      };
    }
    case "unused_route": {
      const m = w.message.match(/Route ([A-Z]+ [^ ]+)/);
      return {
        title: `Unreferenced Route: ${m?.[1] ?? ""}`,
        what: w.message,
        why: "Unless consumed by external clients or CLI tools, this endpoint increases unmonitored API surface.",
        fix: "Keep if part of your public/CLI API, or remove if obsolete.",
      };
    }
    case "circular_import":
      return {
        title: "Circular Module Dependency",
        what: w.message,
        why: "Mutual imports cause initialization order bugs and tightly couple modules.",
        fix: "Extract shared types or helpers into a separate leaf module.",
      };
    default:
      return {
        title: w.kind.replace(/_/g, " "),
        what: w.message,
        why: "Potential cross-layer inconsistency detected during static analysis.",
        fix: "Inspect the referenced location and align contracts.",
      };
  }
}

export function explainClone(locale: Locale, c: GClone, a?: GNode, b?: GNode) {
  const pct = Math.round(c.similarity * 100);
  if (locale === "tr") {
    if (c.kind === "cross-language") {
      return {
        badge: `%${pct} Diller Arası İkiz`,
        title: `${a?.label ?? "A"} (${a?.lang})  ↔  ${b?.label ?? "B"} (${b?.lang})`,
        detail:
          "Bu iki fonksiyon farklı programlama dillerinde yazılmış olmasına rağmen aynı döngü, koşul ve aritmetik AST iskeletine sahip. İş kuralı değiştiğinde bir taraf unutulursa sunucu ve istemci farklı sonuç üretir.",
        advice: "Hesaplama otoritesini tek bir katmanda (Backend API) toplayın veya ortak kural parametrelerini paylaşın.",
      };
    }
    if (c.kind === "exact") {
      return {
        badge: `%${pct} Birebir Yapısal İkiz`,
        title: `${a?.label ?? "A"}  ↔  ${b?.label ?? "B"}`,
        detail:
          "Değişken adları farklı olsa da soyut sözdizimi ağacı (AST) %100 aynı. Genellikle yapay zekanın veya farklı geliştiricilerin mevcut yardımcıyı fark etmeden aynı mantığı yeniden yazmasıyla oluşur.",
        advice: "İki kopyadan birini ortak modüle taşıyıp tüm çağrıları tek fonksiyonda birleştirin.",
      };
    }
    return {
      badge: `%${pct} Yakın Yapısal Klon`,
      title: `${a?.label ?? "A"}  ↔  ${b?.label ?? "B"}`,
      detail: "Kontrol akışı ve işlem adımları büyük ölçüde örtüşüyor; yalnızca küçük farklar bulunuyor.",
      advice: "Farklılaşan kısmı parametre haline getirip ortak gövdeyi tek fonksiyonda toplayın.",
    };
  }

  if (c.kind === "cross-language") {
    return {
      badge: `${pct}% Cross-Language Twin`,
      title: `${a?.label ?? "A"} (${a?.lang})  ↔  ${b?.label ?? "B"} (${b?.lang})`,
      detail:
        "Written in different languages yet sharing the same loop, branch, and arithmetic AST skeleton. Updating a rule on one side while forgetting the other causes silent client/server divergence.",
      advice: "Consolidate authoritative calculation on the backend or share rule parameters from a single source.",
    };
  }
  if (c.kind === "exact") {
    return {
      badge: `${pct}% Exact Structural Twin`,
      title: `${a?.label ?? "A"}  ↔  ${b?.label ?? "B"}`,
      detail:
        "100% identical AST structure with renamed identifiers — commonly introduced when AI assistants or teammates re-implement existing helpers.",
      advice: "Extract into a shared utility module and route all call sites to one implementation.",
    };
  }
  return {
    badge: `${pct}% Near Structural Clone`,
    title: `${a?.label ?? "A"}  ↔  ${b?.label ?? "B"}`,
    detail: "Control flow and operations strongly overlap with minor local variations.",
    advice: "Parameterize the differing behavior and unify the shared body.",
  };
}

export function describeNode(locale: Locale, n: GNode): string {
  if (locale === "tr") {
    switch (n.kind) {
      case "func":
        return `${n.file ?? ""} dosyasında tanımlı ${n.lang ?? ""} fonksiyonu (${n.line ?? "?"}–${n.end_line ?? "?"} satırları).`;
      case "route":
        return n.meta?.missing
          ? "İstemcinin çağırdığı ancak sunucuda karşılığı bulunmayan HTTP uç noktası."
          : `${n.file ?? ""}:${n.line ?? ""} üzerinde tanımlı HTTP API uç noktası.`;
      case "table":
        return `${n.file ?? "Veritabanı"} şemasında tanımlı SQL tablosu.`;
      case "column":
        return "SQL tablosuna ait veri sütunu. Sorgular ve JSON yanıtları üzerinden üst katmanlara taşınır.";
      case "env":
        return n.file
          ? `${n.file}:${n.line ?? ""} içinde tanımlı ortam değişkeni.`
          : "Kod içinde okunan ancak .env dosyasında tanımlanmamış ortam değişkeni.";
      case "file":
        return `Kaynak dosya (${n.lang ?? "kod"}). Seçildiğinde içindeki tüm fonksiyonların toplam etkisini gösterir.`;
      default:
        return n.label;
    }
  }
  switch (n.kind) {
    case "func":
      return `${n.lang ?? ""} function defined in ${n.file ?? ""} (lines ${n.line ?? "?"}–${n.end_line ?? "?"}).`;
    case "route":
      return n.meta?.missing
        ? "HTTP endpoint called by client code with no matching backend route handler."
        : `HTTP API endpoint defined at ${n.file ?? ""}:${n.line ?? ""}.`;
    case "table":
      return `SQL table declared in ${n.file ?? "schema"}.`;
    case "column":
      return "SQL column flowing through backend queries and API JSON responses.";
    case "env":
      return n.file
        ? `Environment variable defined at ${n.file}:${n.line ?? ""}.`
        : "Environment variable read in code but missing from .env files.";
    case "file":
      return `Source file (${n.lang ?? "code"}). Shows combined blast radius of its functions.`;
    default:
      return n.label;
  }
}

const ROLE_LABELS: Record<Locale, Record<string, string>> = {
  tr: {
    ui_component: "UI Bileşeni",
    api_client: "HTTP / API İstemcisi",
    api_handler: "API Rota İşleyicisi",
    data_access: "Veri Erişim & Sorgu",
    orm_schema: "ORM Şema Modeli",
    business_logic: "İş Mantığı / Servis",
    shared_contract: "Ortak Modül (Backend + Frontend)",
  },
  en: {
    ui_component: "UI Component",
    api_client: "HTTP / API Client",
    api_handler: "API Route Handler",
    data_access: "Data Access & Query",
    orm_schema: "ORM Schema Model",
    business_logic: "Business Logic / Service",
    shared_contract: "Shared Module (Backend + Frontend)",
  },
};

const REASON_LABELS: Record<Locale, Record<string, string>> = {
  tr: {
    jsx_ast: "JSX arayüz sözdizimi",
    use_client: '"use client" direktifi',
    dom_api: "Tarayıcı DOM API",
    ui_framework: "Arayüz kütüphanesi importu",
    ui_hooks: "UI / React Hook kullanımı",
    client_env: "İstemci ortam anahtarı",
    http_client: "HTTP API istemci çağrısı",
    http_route_def: "HTTP endpoint/router tanımı",
    use_server: '"use server" direktifi',
    orm_model_def: "ORM tablo modeli",
    orm_schema_ast: "ORM şema tanımı",
    node_runtime: "Node.js sunucu modülü",
    server_framework: "Sunucu çatısı importu",
    db_driver: "Veritabanı / ORM sürücüsü",
    server_runtime: "Sunucu çalışma zamanı API",
    sql_orm_query: "SQL / ORM veritabanı sorgusu",
    server_env: "Sunucu .env okuma",
    imported_by_backend: "Backend kodu tarafından çağrılıyor",
    imported_by_frontend: "Frontend kodu tarafından çağrılıyor",
    shared_graph: "Hem Backend hem Frontend çağırıyor",
    lang_runtime_default: "Sunucu çalışma zamanı",
    lang_browser_default: "İstemci betiği",
  },
  en: {
    jsx_ast: "JSX UI syntax",
    use_client: '"use client" directive',
    dom_api: "Browser DOM API",
    ui_framework: "UI framework import",
    ui_hooks: "UI / React hooks",
    client_env: "Client env prefix",
    http_client: "HTTP API client call",
    http_route_def: "HTTP route/router definition",
    use_server: '"use server" directive',
    orm_model_def: "ORM table model",
    orm_schema_ast: "ORM schema definition",
    node_runtime: "Node.js runtime module",
    server_framework: "Server framework import",
    db_driver: "Database / ORM driver",
    server_runtime: "Server runtime API",
    sql_orm_query: "SQL / ORM query execution",
    server_env: "Server .env read",
    imported_by_backend: "Imported by backend code",
    imported_by_frontend: "Imported by frontend code",
    shared_graph: "Imported by Backend & Frontend",
    lang_runtime_default: "Server runtime",
    lang_browser_default: "Client script",
  },
};

export function describeSemanticRole(
  locale: Locale,
  n: GNode,
): { title: string; roleLabel: string; reasons: string[] } | null {
  const role = typeof n.meta?.role === "string" ? n.meta.role : null;
  if (!role) return null;
  const rawReasons = Array.isArray(n.meta?.stack_reasons)
    ? (n.meta.stack_reasons as unknown[]).filter((x): x is string => typeof x === "string")
    : [];
  const roleLabel = ROLE_LABELS[locale][role] ?? role;
  const reasons = rawReasons.map((r) => REASON_LABELS[locale][r] ?? r);
  return {
    title: locale === "tr" ? "Kod Analizi Tespiti" : "AST Stack Detection",
    roleLabel,
    reasons,
  };
}
