import type { Affected, GNode, ImpactResult, Locale, Snippet } from "./types";

export interface WaveDiagnostic {
  errorCode: string;
  errorStage: string;
  severity: "high" | "medium";
  headline: string;
  whatHappens: string;
  howToFix: string;
  consoleTrace: string;
  hitLines: Set<number>;
  focusLine: number | null;
  chain: GNode[];
}

function toCamel(s: string): string {
  return s.replace(/_([a-zA-Z0-9])/g, (_, c: string) => c.toUpperCase());
}

export function buildCausalChain(
  impact: ImpactResult,
  nodeOf: (id: string) => GNode | undefined,
  item: Affected,
): GNode[] {
  const byId = new Map(impact.affected.map((a) => [a.id, a]));
  const chainIds: string[] = [item.id];
  let cur: Affected | undefined = item;
  let guard = 0;
  while (cur && guard++ < 16) {
    chainIds.push(cur.from);
    cur = byId.get(cur.from);
  }
  chainIds.reverse();
  const out: GNode[] = [];
  for (const id of chainIds) {
    const n = nodeOf(id);
    if (n && (out.length === 0 || out[out.length - 1].id !== n.id)) {
      out.push(n);
    }
  }
  return out;
}

export function findBreakpointLines(
  snippet: Snippet | undefined,
  item: Affected,
  target: GNode,
  fromNode: GNode | undefined,
  selfNode: GNode | undefined,
): { hitLines: Set<number>; firstLineNo: number | null; firstLineCode: string | null } {
  const hitLines = new Set<number>();
  if (!snippet) {
    return { hitLines, firstLineNo: selfNode?.line ?? null, firstLineCode: null };
  }

  const needles = new Set<string>();
  const addToken = (raw: string | undefined | null) => {
    if (!raw) return;
    const cleaned = raw.trim();
    if (cleaned.length >= 3) needles.add(cleaned);
  };

  const fromShort = fromNode?.label.split("::").pop()?.split(".").pop();
  const targetShort = target.label.split("::").pop()?.split(".").pop();

  if (item.via === "calls" || item.via === "uses" || item.via === "imports") {
    addToken(fromShort);
    if (fromNode?.file) {
      const stem = fromNode.file.split("/").pop()?.replace(/\.[^.]+$/, "");
      addToken(stem);
    }
  } else if (item.via === "requests") {
    const rawPath = (fromNode?.label ?? "").replace(/^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+/i, "");
    const staticSegs = rawPath
      .split("/")
      .filter((seg) => seg && !seg.includes("{") && !seg.startsWith(":"));
    if (staticSegs.length >= 2) {
      addToken("/" + staticSegs.slice(0, 2).join("/"));
    } else if (staticSegs[0]) {
      addToken("/" + staticSegs[0]);
    }
    addToken("fetch(");
  } else if (item.via === "handled_by") {
    addToken(fromShort);
    const rawPath = (selfNode?.label ?? "").replace(/^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+/i, "");
    const firstSeg = rawPath.split("/").filter((s) => s && !s.includes("{"))[0];
    if (firstSeg) addToken("/" + firstSeg);
  } else if (item.via === "queries" || item.via === "uses_column") {
    addToken(fromShort);
    addToken(targetShort);
  } else if (item.via === "field_use") {
    if (fromShort) {
      addToken(fromShort);
      addToken(toCamel(fromShort));
    }
    if (targetShort) {
      addToken(targetShort);
      addToken(toCamel(targetShort));
    }
  } else if (item.via === "reads_env") {
    addToken(fromNode?.label);
    addToken(target.label);
  }

  const lines = snippet.code.split("\n");
  let firstLineNo: number | null = null;
  let firstLineCode: string | null = null;

  lines.forEach((line, idx) => {
    const ln = snippet.start + idx;
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("//") || trimmed.startsWith("#")) return;
    for (const needle of needles) {
      if (line.includes(needle)) {
        // Avoid highlighting a function's own declaration line when searching for inner call lines
        if (
          item.via === "calls" &&
          selfNode?.label &&
          ln === selfNode.line &&
          !line.includes(fromShort ?? "__none__")
        ) {
          continue;
        }
        hitLines.add(ln);
        if (firstLineNo === null) {
          firstLineNo = ln;
          firstLineCode = trimmed;
        }
        break;
      }
    }
  });

  if (firstLineNo === null && selfNode?.line) {
    firstLineNo = selfNode.line;
    const offset = selfNode.line - snippet.start;
    if (offset >= 0 && offset < lines.length) {
      hitLines.add(selfNode.line);
      firstLineCode = lines[offset].trim();
    }
  }

  return { hitLines, firstLineNo, firstLineCode };
}

export function diagnoseWaveFailure(
  locale: Locale,
  impact: ImpactResult,
  item: Affected,
  target: GNode,
  nodeOf: (id: string) => GNode | undefined,
  snippet: Snippet | undefined,
): WaveDiagnostic {
  const tr = locale === "tr";
  const selfNode = nodeOf(item.id);
  const fromNode = nodeOf(item.from);
  const chain = buildCausalChain(impact, nodeOf, item);
  const bp = findBreakpointLines(snippet, item, target, fromNode, selfNode);

  const lang = selfNode?.lang ?? "";
  const isTs = lang === "typescript";
  const isPy = lang === "python";
  const fromLabel = fromNode?.label ?? target.label;
  const selfLabel = selfNode?.label ?? item.id;
  const loc = `${selfNode?.file ?? "?"}:${bp.firstLineNo ?? selfNode?.line ?? 1}`;
  const codeSample = bp.firstLineCode ? `\n  > ${bp.firstLineNo ?? 1} | ${bp.firstLineCode}` : "";
  const chainText = chain.map((n) => n.label).join(" → ");

  let errorCode = "RuntimeError";
  let errorStage = tr ? "Çalışma Zamanı" : "Runtime";
  let severity: "high" | "medium" = "high";
  let headline = "";
  let whatHappens = "";
  let howToFix = "";
  let rawErrLine = "";

  switch (item.via) {
    case "calls": {
      errorCode = isTs ? "TS2554 / TypeError" : isPy ? "TypeError (Python)" : "TypeError / CallError";
      errorStage = isTs
        ? tr ? "Derleme & Çalışma Zamanı" : "Compile & Runtime"
        : tr ? "Çalışma Zamanı (Runtime)" : "Runtime Execution";
      headline = tr
        ? `«${fromLabel}» çağrısında imza veya dönüş tipi kırılması`
        : `Signature or return-value breakage calling «${fromLabel}»`;
      whatHappens = tr
        ? `«${target.label}» üzerinde yapacağınız değişiklik «${fromLabel}» fonksiyonunun parametre sayısını, tipini veya dönüş değerini değiştirirse; «${selfLabel}» içindeki çağrı satırı eski veri yapısını beklediği için doğrudan çöker veya hatalı sonuç üretir.`
        : `If changing «${target.label}» alters the parameters or return shape of «${fromLabel}», the call inside «${selfLabel}» still expects the old contract and throws a type/argument error or computes corrupted state.`;
      howToFix = tr
        ? `${loc} satırındaki «${fromLabel}(...)» çağrısının argümanlarını ve dönen değerin atandığı değişkeni yeni sözleşmeye göre güncelleyin.`
        : `Update the «${fromLabel}(...)» call arguments and return-value handling at ${loc}.`;
      rawErrLine = isTs
        ? `error TS2554 / TypeError: Call to '${fromLabel}' failed — argument or return contract mismatch.`
        : `TypeError: '${fromLabel}()' incompatible arguments or unexpected return value.`;
      break;
    }
    case "uses":
    case "imports": {
      errorCode = isTs ? "TS2305 / SyntaxError" : isPy ? "ImportError" : "ModuleResolutionError";
      errorStage = tr ? "Modül Yükleme / Derleme" : "Module Load / Compile";
      severity = "medium";
      headline = tr
        ? `«${fromLabel}» modül içe aktarma (import) bağlantısı kopabilir`
        : `Module import binding to «${fromLabel}» breaks on rename/move`;
      whatHappens = tr
        ? `«${fromLabel}» yeniden adlandırılır, silinir veya başka bir dosyaya taşınırsa bu dosyanın en üstündeki import ifadesi çözümlenemez ve bu dosyadaki tüm bileşenler yüklenmeden hata verir.`
        : `If «${fromLabel}» is renamed, removed, or moved to another module, this file's import statement fails during startup/compilation.`;
      howToFix = tr
        ? `${loc} konumundaki import satırında sembol adını veya dosya yolunu eşzamanlı güncelleyin.`
        : `Update the imported symbol name or module path at ${loc}.`;
      rawErrLine = isTs
        ? `error TS2305: Module has no exported member '${fromLabel}'.`
        : `ImportError: cannot import name '${fromLabel}'`;
      break;
    }
    case "handled_by": {
      errorCode = "HTTP 500 / HTTP 422";
      errorStage = tr ? "API Sözleşmesi (HTTP)" : "HTTP API Contract";
      headline = tr
        ? `«${selfLabel}» API uç noktasında yanıt şeması veya 500 çökmesi`
        : `«${selfLabel}» endpoint returns HTTP 500 or altered JSON payload`;
      whatHappens = tr
        ? `Bu HTTP uç noktası gelen istekleri «${fromLabel}» ile işliyor. Alt katmandaki kural veya sorgu değiştiğinde bu endpoint ya 500 Internal Server Error döndürür ya da istemcilere giden JSON yanıt şemasını değiştirir.`
        : `This HTTP endpoint delegates requests to «${fromLabel}». Any unhandled exception or altered return object changes the live API contract exposed to clients.`;
      howToFix = tr
        ? `Endpoint yanıt modelini (DTO / JSON alan adları ve durum kodları) kontrol edip bağlı istemcilerle uyumlu tutun.`
        : `Verify the endpoint response schema (JSON keys & status codes) matches all downstream frontend consumers.`;
      rawErrLine = `HTTP/1.1 500 Internal Server Error — Route ${selfLabel} failed in handler '${fromLabel}'`;
      break;
    }
    case "requests": {
      errorCode = "HTTP 404 / 500 · FetchError";
      errorStage = tr ? "Ağ İsteği & İstemci" : "Client Network Request";
      headline = tr
        ? `İstemci «${fromLabel}» ağ isteğinde başarısız yanıt veya şema uyuşmazlığı`
        : `Client request to «${fromLabel}» fails or receives unexpected JSON`;
      whatHappens = tr
        ? `«${selfLabel}» fonksiyonu sunucudaki «${fromLabel}» adresine HTTP isteği (fetch) atıyor. Endpoint adresi, metodu veya döndürdüğü JSON alanları değişirse istemci tarafında ağ hatası veya eksik veri oluşur.`
        : `«${selfLabel}» issues an HTTP fetch to «${fromLabel}». Changing the route URL, HTTP method, or JSON response fields breaks client data fetching.`;
      howToFix = tr
        ? `${loc} satırındaki istek URL'sini, HTTP metodunu ve res.json() dönüş tipini yeni API sözleşmesiyle eşleştirin.`
        : `Align the request URL, method, and parsed JSON response shape at ${loc}.`;
      rawErrLine = `FetchError: Request to '${fromLabel}' returned 500 / unexpected JSON payload in '${selfLabel}'.`;
      break;
    }
    case "queries":
    case "uses_column": {
      errorCode = "SQLSTATE 42703 / OperationalError";
      errorStage = tr ? "Veritabanı Sorgu Motoru" : "Database Query Engine";
      headline = tr
        ? `Veritabanı sorgusunda «${fromLabel}» şema/sütun hatası`
        : `SQL / ORM query fails against modified «${fromLabel}» schema`;
      whatHappens = tr
        ? `«${selfLabel}» doğrudan «${fromLabel}» tablosunu veya sütununu sorguluyor. Sütun adı silinir/değişirse veritabanı 'column does not exist' hatası fırlatır; tip değişirse dönüşüm hatası yaşanır.`
        : `«${selfLabel}» directly queries «${fromLabel}». Renaming, dropping, or re-typing the column/table causes SQL execution to abort at runtime.`;
      howToFix = tr
        ? `${loc} konumundaki SQL cümlesini veya ORM model sorgusunu yeni şema adıyla güncelleyin.`
        : `Update the SQL statement or ORM column reference at ${loc} alongside your database migration.`;
      rawErrLine = `ERROR 42703 (UndefinedColumn) / OperationalError: column or relation '${fromLabel}' does not exist.`;
      break;
    }
    case "field_use": {
      const colTail = fromLabel.split(".").pop() ?? fromLabel;
      const camelTail = toCamel(colTail);
      errorCode = "TypeError / UI undefined";
      errorStage = tr ? "Arayüz Render (UI)" : "Frontend UI Render";
      headline = tr
        ? `Arayüzde «${camelTail}» / «${colTail}» alanı tanımsız (undefined / NaN) kalır`
        : `UI reads undefined JSON property «${camelTail}» / «${colTail}»`;
      whatHappens = tr
        ? `Veritabanındaki «${target.label}» sütunu değiştiğinde API yanıtındaki JSON alanı da değişir; ancak «${selfLabel}» bileşeni hala eski «.${camelTail}» alanını okuduğu için ekranda boş veri, NaN veya TypeError çökmesi oluşur.`
        : `Renaming or altering «${target.label}» changes the API JSON field, while «${selfLabel}» still reads «.${camelTail}», rendering undefined/NaN or crashing the component.`;
      howToFix = tr
        ? `${loc} satırındaki nesne alanı erişimini (.${camelTail}) yeni API yanıt alanıyla güncelleyin.`
        : `Update the property access (.${camelTail}) at ${loc} to match the updated API DTO.`;
      rawErrLine = `Uncaught TypeError: Property '${camelTail}' is undefined on API response object in '${selfLabel}'.`;
      break;
    }
    case "reads_env": {
      errorCode = isPy ? "KeyError / ValueError" : "ConfigError (undefined env)";
      errorStage = tr ? "Ortam Yapılandırması (.env)" : "Environment Configuration";
      headline = tr
        ? `«${fromLabel}» ortam değişkeni eksik veya geçersiz değerde`
        : `Missing or invalid «${fromLabel}» environment configuration`;
      whatHappens = tr
        ? `«${selfLabel}» çalışma anında «${fromLabel}» anahtarını okuyor. Anahtar adı değişirse veya boş/hatalı formatta kalırsa varsayılan bağlantı ya da hesaplama mantığı bozulur.`
        : `«${selfLabel}» reads «${fromLabel}» at runtime. Renaming or misconfiguring this key causes empty/NaN values or startup failure.`;
      howToFix = tr
        ? `.env dosyasını ve ${loc} satırındaki ortam değişkeni okuma kodunu birlikte güncelleyin.`
        : `Keep .env definitions and the environment read at ${loc} synchronized.`;
      rawErrLine = `ConfigError: Environment variable '${fromLabel}' is undefined or malformed at ${loc}.`;
      break;
    }
    default: {
      errorCode = "DependencyBreak";
      headline = tr ? `«${fromLabel}» bağımlılığı etkileniyor` : `Dependent on «${fromLabel}»`;
      whatHappens = tr
        ? `«${selfLabel}» bileşeni «${fromLabel}» üzerindeki değişiklikten doğrudan veya dolaylı olarak etkilenir.`
        : `«${selfLabel}» depends on «${fromLabel}» and may break if its contract changes.`;
      howToFix = tr ? `${loc} konumunu gözden geçirin.` : `Review ${loc} after modifying «${target.label}».`;
      rawErrLine = `Error at ${loc}: upstream dependency '${fromLabel}' changed.`;
    }
  }

  const consoleTrace = [
    `[${errorCode}] ${loc}`,
    rawErrLine + codeSample,
    `  ${tr ? "Kırılma Zinciri" : "Blast Chain"}: ${chainText}`,
  ].join("\n");

  return {
    errorCode,
    errorStage,
    severity,
    headline,
    whatHappens,
    howToFix,
    consoleTrace,
    hitLines: bp.hitLines,
    focusLine: bp.firstLineNo,
    chain,
  };
}
