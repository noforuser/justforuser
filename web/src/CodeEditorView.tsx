import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { explainClone, explainWarning, t, type CategoryColors } from "./i18n";
import { IconSave, IconSearch } from "./Icons";
import type { AnalysisData, GNode, Locale } from "./types";

export interface EditorIssue {
  id: string;
  file: string;
  line: number;
  severity: "high" | "medium" | "low";
  codeBadge: string;
  title: string;
  detail: string;
  fix: string;
  twinFile?: string;
  twinLine?: number;
}

function parseFileLineFromMsg(msg: string): { file: string; line: number } | null {
  const m = /^([^\s:]+):(\d+)\b/.exec(msg.trim());
  if (!m) return null;
  return { file: m[1], line: Math.max(1, Number(m[2]) || 1) };
}

export function collectProjectDiagnostics(data: AnalysisData, locale: Locale): EditorIssue[] {
  const tr = locale === "tr";
  const nodesById = new Map<string, GNode>(data.nodes.map((n) => [n.id, n]));
  const fileSet = new Set<string>(
    data.nodes.filter((n) => n.kind === "file" && n.file).map((n) => n.file!),
  );
  const issues: EditorIssue[] = [];

  // 1. Syntax / Parse errors attached to file nodes
  for (const n of data.nodes) {
    if (n.kind !== "file" || !n.file) continue;
    const rawSyn = Array.isArray(n.meta?.syntax_errors) ? n.meta.syntax_errors : [];
    rawSyn.forEach((entry, idx) => {
      if (entry && typeof entry === "object" && "line" in entry && "message" in entry) {
        const ln = Math.max(1, Number((entry as { line: unknown }).line) || 1);
        const msg = String((entry as { message: unknown }).message);
        issues.push({
          id: `syn:${n.file}:${ln}:${idx}`,
          file: n.file!,
          line: ln,
          severity: "high",
          codeBadge: "SYNTAX ERROR",
          title: tr ? "Sözdizimi (Parse) Hatası" : "Syntax / Parse Error",
          detail: msg,
          fix: tr
            ? `${n.file}:${ln} satırındaki parantez, girinti veya sözdizimi hatasını düzeltip kaydedin.`
            : `Fix the syntax or indentation error around ${n.file}:${ln} and save.`,
        });
      }
    });
  }

  // 2. Architectural & Contract warnings
  const badgeByKind: Record<string, string> = {
    missing_endpoint: "HTTP 404 · CONTRACT",
    method_mismatch: "HTTP 405 · METHOD",
    undefined_env: "ENV UNDEFINED",
    unused_env: "UNUSED ENV",
    unused_route: "UNUSED ROUTE",
    unknown_table: "SQL TABLE ERROR",
    circular_import: "CIRCULAR IMPORT",
  };

  data.warnings.forEach((w, idx) => {
    const ex = explainWarning(locale, w);
    const badge = badgeByKind[w.kind] ?? w.kind.toUpperCase();
    const parsed = parseFileLineFromMsg(w.message);
    if (parsed && fileSet.has(parsed.file)) {
      issues.push({
        id: `warn:${idx}:${parsed.file}:${parsed.line}`,
        file: parsed.file,
        line: parsed.line,
        severity: w.severity,
        codeBadge: badge,
        title: ex.title,
        detail: ex.what,
        fix: ex.fix,
      });
      return;
    }

    const linked = w.node ? nodesById.get(w.node) : undefined;
    if (w.kind === "undefined_env" && linked) {
      const sites = Array.isArray(linked.meta?.read_sites) ? linked.meta.read_sites : [];
      if (sites.length > 0) {
        sites.forEach((st, sIdx) => {
          if (st && typeof st === "object" && "file" in st && "line" in st) {
            const f = String((st as { file: unknown }).file);
            const ln = Math.max(1, Number((st as { line: unknown }).line) || 1);
            if (fileSet.has(f)) {
              issues.push({
                id: `warn:${idx}:${f}:${ln}:${sIdx}`,
                file: f,
                line: ln,
                severity: w.severity,
                codeBadge: badge,
                title: ex.title,
                detail: ex.what,
                fix: ex.fix,
              });
            }
          }
        });
        return;
      }
    }

    if (linked?.file && fileSet.has(linked.file)) {
      issues.push({
        id: `warn:${idx}:${linked.file}:${linked.line ?? 1}`,
        file: linked.file,
        line: linked.line ?? 1,
        severity: w.severity,
        codeBadge: badge,
        title: ex.title,
        detail: ex.what,
        fix: ex.fix,
      });
    }
  });

  // 3. Structural & Cross-Language AST Twins
  data.clones.forEach((c, idx) => {
    const na = nodesById.get(c.a);
    const nb = nodesById.get(c.b);
    if (!na?.file || !nb?.file) return;
    const info = explainClone(locale, c, na, nb);
    const pct = Math.round(c.similarity * 100);
    const badge = c.kind === "cross-language" ? `AST TWIN ${pct}%` : `CLONE ${pct}%`;

    if (fileSet.has(na.file)) {
      issues.push({
        id: `twin:${idx}:a`,
        file: na.file,
        line: na.line ?? 1,
        severity: c.kind === "cross-language" ? "high" : "medium",
        codeBadge: badge,
        title: `${na.label} ↔ ${nb.label}`,
        detail: info.detail,
        fix: info.advice,
        twinFile: nb.file,
        twinLine: nb.line ?? 1,
      });
    }
    if (fileSet.has(nb.file)) {
      issues.push({
        id: `twin:${idx}:b`,
        file: nb.file,
        line: nb.line ?? 1,
        severity: c.kind === "cross-language" ? "high" : "medium",
        codeBadge: badge,
        title: `${nb.label} ↔ ${na.label}`,
        detail: info.detail,
        fix: info.advice,
        twinFile: na.file,
        twinLine: na.line ?? 1,
      });
    }
  });

  const sevRank = (s: string) => (s === "high" ? 0 : s === "medium" ? 1 : 2);
  issues.sort((a, b) => sevRank(a.severity) - sevRank(b.severity) || a.file.localeCompare(b.file) || a.line - b.line);
  return issues;
}

const LINE_HEIGHT_PX = 20;

export function CodeEditorView({
  colors,
  locale,
  isLive,
  publicDemo,
  data,
  targetFile,
  targetLine,
  onSelectTarget,
  onSaved,
}: {
  colors: CategoryColors;
  locale: Locale;
  isLive: boolean;
  publicDemo: boolean;
  data: AnalysisData;
  targetFile: string | null;
  targetLine: number | null;
  onSelectTarget: (file: string, line?: number | null) => void;
  onSaved: () => Promise<void>;
}) {
  const s = t(locale);
  const tr = locale === "tr";

  const allIssues = useMemo(() => collectProjectDiagnostics(data, locale), [data, locale]);
  const issuesByFile = useMemo(() => {
    const m = new Map<string, EditorIssue[]>();
    for (const iss of allIssues) {
      if (!m.has(iss.file)) m.set(iss.file, []);
      m.get(iss.file)!.push(iss);
    }
    return m;
  }, [allIssues]);

  const fileNodes = useMemo(() => {
    const list = data.nodes.filter((n) => n.kind === "file" && n.file);
    return list.sort((a, b) => {
      const ia = issuesByFile.get(a.file!)?.length ?? 0;
      const ib = issuesByFile.get(b.file!)?.length ?? 0;
      if ((ia > 0) !== (ib > 0)) return ib > 0 ? 1 : -1;
      return a.file!.localeCompare(b.file!);
    });
  }, [data, issuesByFile]);

  const [fileQuery, setFileQuery] = useState("");
  const [diagTab, setDiagTab] = useState<"file" | "all">("file");

  const activeFile = useMemo(() => {
    if (targetFile && fileNodes.some((f) => f.file === targetFile)) return targetFile;
    return fileNodes[0]?.file ?? null;
  }, [targetFile, fileNodes]);

  const activeFileNode = useMemo(
    () => fileNodes.find((n) => n.file === activeFile),
    [fileNodes, activeFile],
  );

  const [diskContent, setDiskContent] = useState<string>("");
  const [draft, setDraft] = useState<string>("");
  const [readonly, setReadonly] = useState<boolean>(publicDemo || !isLive);
  const [loadingFile, setLoadingFile] = useState<boolean>(false);
  const [saving, setSaving] = useState<boolean>(false);
  const [saveMsg, setSaveMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [activeLine, setActiveLine] = useState<number | null>(targetLine);

  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const gutterRef = useRef<HTMLDivElement>(null);

  const isDirty = draft !== diskContent;

  const scrollToLine = useCallback((ln: number) => {
    setActiveLine(ln);
    const ta = textareaRef.current;
    if (!ta) return;
    const top = Math.max(0, (ln - 4) * LINE_HEIGHT_PX);
    ta.scrollTop = top;
    if (gutterRef.current) gutterRef.current.scrollTop = top;
  }, []);

  // Load file content whenever activeFile changes
  useEffect(() => {
    if (!activeFile) return;
    setSaveMsg(null);

    if (!isLive) {
      const snip = data.snippets?.[`file:${activeFile}`];
      const fallback = snip?.code ?? "";
      setDiskContent(fallback);
      setDraft(fallback);
      setReadonly(true);
      return;
    }

    let cancelled = false;
    setLoadingFile(true);
    fetch(`/api/file?path=${encodeURIComponent(activeFile)}`)
      .then(async (r) => {
        if (!r.ok) {
          const err = await r.json().catch(() => ({ detail: r.statusText }));
          throw new Error(err.detail ?? r.statusText);
        }
        return r.json() as Promise<{ path: string; content: string; readonly: boolean }>;
      })
      .then((res) => {
        if (cancelled) return;
        setDiskContent(res.content);
        setDraft(res.content);
        setReadonly(res.readonly || publicDemo);
      })
      .catch((e) => {
        if (cancelled) return;
        setSaveMsg({ kind: "err", text: e instanceof Error ? e.message : String(e) });
      })
      .finally(() => {
        if (!cancelled) setLoadingFile(false);
      });

    return () => {
      cancelled = true;
    };
  }, [activeFile, isLive, publicDemo, data.snippets]);

  // Jump to requested targetLine when it changes or file finishes loading
  useEffect(() => {
    if (!loadingFile && targetLine && targetLine > 0) {
      const timer = window.setTimeout(() => scrollToLine(targetLine), 30);
      return () => window.clearTimeout(timer);
    }
  }, [loadingFile, targetLine, activeFile, scrollToLine]);

  const handleSave = useCallback(async () => {
    if (!activeFile || readonly || saving || !isLive) return;
    setSaving(true);
    setSaveMsg(null);
    try {
      const r = await fetch("/api/file", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: activeFile, content: draft }),
      });
      if (!r.ok) {
        const body = await r.json().catch(() => ({ detail: r.statusText }));
        throw new Error(body.detail ?? r.statusText);
      }
      setDiskContent(draft);
      await onSaved();
      setSaveMsg({ kind: "ok", text: s.editorSavedToast });
    } catch (e) {
      setSaveMsg({ kind: "err", text: e instanceof Error ? e.message : String(e) });
    } finally {
      setSaving(false);
    }
  }, [activeFile, readonly, saving, isLive, draft, onSaved, s.editorSavedToast]);

  const lines = useMemo(() => draft.split("\n"), [draft]);
  const fileIssues = useMemo(
    () => (activeFile ? issuesByFile.get(activeFile) ?? [] : []),
    [activeFile, issuesByFile],
  );

  const lineSeverityMap = useMemo(() => {
    const m = new Map<number, "high" | "medium" | "low">();
    for (const iss of fileIssues) {
      const prev = m.get(iss.line);
      if (!prev || iss.severity === "high" || (iss.severity === "medium" && prev === "low")) {
        m.set(iss.line, iss.severity);
      }
    }
    return m;
  }, [fileIssues]);

  const filteredFiles = useMemo(() => {
    if (!fileQuery.trim()) return fileNodes;
    const q = fileQuery.toLowerCase();
    return fileNodes.filter((n) => (n.file ?? "").toLowerCase().includes(q));
  }, [fileNodes, fileQuery]);

  const layerColor = (layer: string | null) =>
    (colors as Record<string, string>)[layer ?? ""] ?? "#8a919e";

  const switchFile = (nextPath: string, jumpLine?: number | null) => {
    if (isDirty) {
      const ok = window.confirm(
        tr
          ? "Kaydedilmemiş değişiklikleriniz var. Dosyadan ayrılmak istiyor musunuz?"
          : "You have unsaved changes. Discard them and switch files?",
      );
      if (!ok) return;
    }
    onSelectTarget(nextPath, jumpLine ?? null);
  };

  return (
    <div className="editor-workspace">
      {/* ======================== LEFT: PROJECT FILE EXPLORER ======================== */}
      <aside className="editor-files">
        <div className="sim-picker-head">
          <div className="section-title">
            {s.editorFilesTitle} ({fileNodes.length})
          </div>
          <div className="search-box" style={{ margin: "6px 0 0" }}>
            <IconSearch />
            <input
              placeholder={s.editorFilterPlaceholder}
              value={fileQuery}
              onChange={(e) => setFileQuery(e.target.value)}
            />
          </div>
        </div>
        <div className="sidebar-scroll">
          {filteredFiles.map((fn) => {
            const fpath = fn.file!;
            const parts = fpath.split("/");
            const base = parts.pop() ?? fpath;
            const dir = parts.join("/");
            const fIssues = issuesByFile.get(fpath) ?? [];
            const hasHigh = fIssues.some((i) => i.severity === "high");
            return (
              <button
                key={fn.id}
                type="button"
                className={fpath === activeFile ? "editor-file-row active" : "editor-file-row"}
                onClick={() => switchFile(fpath, fIssues[0]?.line ?? null)}
                title={fpath}
              >
                <i className="swatch" style={{ background: layerColor(fn.layer) }} />
                <div className="ef-names">
                  <span className="ef-base">{base}</span>
                  {dir && <span className="ef-dir mono muted">{dir}/</span>}
                </div>
                {fIssues.length > 0 && (
                  <span className={hasHigh ? "ef-badge high" : "ef-badge medium"}>{fIssues.length}</span>
                )}
              </button>
            );
          })}
        </div>
      </aside>

      {/* ======================== CENTER: CODE EDITOR & SAVE BAR ======================== */}
      <section className="editor-main">
        <div className="editor-toolbar">
          <div className="et-left">
            {activeFileNode && (
              <i className="swatch" style={{ background: layerColor(activeFileNode.layer) }} />
            )}
            <span className="et-path mono">{activeFile ?? "—"}</span>
            {activeFileNode?.lang && <span className="kind-code">{activeFileNode.lang.toUpperCase()}</span>}
            {isDirty && <span className="et-dirty-pill">● {s.editorModifiedTag}</span>}
          </div>

          <div className="et-right">
            {saveMsg && (
              <span className={saveMsg.kind === "ok" ? "et-toast ok" : "et-toast err"}>
                {saveMsg.text}
              </span>
            )}
            {readonly ? (
              <span className="muted small">{s.editorReadonlyNote}</span>
            ) : (
              <>
                <button
                  type="button"
                  className="btn-ghost"
                  disabled={!isDirty || saving}
                  onClick={() => {
                    setDraft(diskContent);
                    setSaveMsg(null);
                  }}
                >
                  {s.editorRevertBtn}
                </button>
                <button
                  type="button"
                  className="import-cta-btn"
                  disabled={saving || loadingFile || !activeFile}
                  onClick={() => void handleSave()}
                  title="Ctrl+S"
                >
                  <IconSave />
                  <span>{saving ? s.editorSavingBtn : `${s.editorSaveBtn} (Ctrl+S)`}</span>
                </button>
              </>
            )}
          </div>
        </div>

        {fileIssues.length > 0 && (
          <div className="editor-issue-strip">
            <span>
              {tr
                ? `Bu dosyada ${fileIssues.length} mevcut hata/bulgu tespit edildi:`
                : `${fileIssues.length} issue(s) detected in this file:`}
            </span>
            <div className="eis-pills">
              {fileIssues.slice(0, 6).map((iss) => (
                <button
                  key={iss.id}
                  type="button"
                  className={`eis-pill ${iss.severity}`}
                  onClick={() => {
                    setDiagTab("file");
                    scrollToLine(iss.line);
                  }}
                >
                  <span>{iss.codeBadge}</span>
                  <span className="mono">:{iss.line}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="editor-surface">
          <div ref={gutterRef} className="editor-gutter" aria-hidden="true">
            {lines.map((_, idx) => {
              const ln = idx + 1;
              const sev = lineSeverityMap.get(ln);
              const isFocused = activeLine === ln;
              return (
                <div
                  key={ln}
                  className={[
                    "eg-line",
                    sev ? `sev-${sev}` : "",
                    isFocused ? "focused" : "",
                  ]
                    .filter(Boolean)
                    .join(" ")}
                  onClick={() => scrollToLine(ln)}
                >
                  <span className="eg-marker">{sev === "high" ? "✖" : sev ? "⚠" : ""}</span>
                  <span className="eg-num">{ln}</span>
                </div>
              );
            })}
          </div>

          <textarea
            ref={textareaRef}
            className="editor-textarea"
            value={loadingFile ? (tr ? "Dosya yükleniyor…" : "Loading file…") : draft}
            readOnly={readonly || loadingFile}
            spellCheck={false}
            autoCapitalize="off"
            autoComplete="off"
            autoCorrect="off"
            onScroll={(e) => {
              if (gutterRef.current) {
                gutterRef.current.scrollTop = e.currentTarget.scrollTop;
              }
            }}
            onChange={(e) => {
              setDraft(e.target.value);
              if (saveMsg) setSaveMsg(null);
            }}
            onKeyDown={(e) => {
              if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
                e.preventDefault();
                void handleSave();
                return;
              }
              if (e.key === "Tab" && !readonly) {
                e.preventDefault();
                const el = e.currentTarget;
                const start = el.selectionStart;
                const end = el.selectionEnd;
                const indent =
                  activeFileNode?.lang === "python" ||
                  activeFileNode?.lang === "java" ||
                  activeFileNode?.lang === "go"
                    ? "    "
                    : "  ";
                const next = draft.slice(0, start) + indent + draft.slice(end);
                setDraft(next);
                requestAnimationFrame(() => {
                  el.selectionStart = el.selectionEnd = start + indent.length;
                });
              }
            }}
          />
        </div>
      </section>

      {/* ======================== RIGHT: EXISTING ERRORS & DIAGNOSTICS ======================== */}
      <aside className="editor-diagnostics">
        <div className="subtabs">
          <button className={diagTab === "file" ? "on" : ""} onClick={() => setDiagTab("file")}>
            {s.editorTabFileIssues} {fileIssues.length > 0 && <em>{fileIssues.length}</em>}
          </button>
          <button className={diagTab === "all" ? "on" : ""} onClick={() => setDiagTab("all")}>
            {s.editorTabAllIssues} {allIssues.length > 0 && <em>{allIssues.length}</em>}
          </button>
        </div>

        <div className="sidebar-scroll">
          {diagTab === "file" ? (
            fileIssues.length === 0 ? (
              <div className="empty-note">{s.editorNoFileIssues}</div>
            ) : (
              <div className="card-list">
                {fileIssues.map((iss) => (
                  <div
                    key={iss.id}
                    className={`list-card sev-${iss.severity} ${activeLine === iss.line ? "diag-selected" : ""}`}
                    onClick={() => scrollToLine(iss.line)}
                  >
                    <div className="card-top">
                      <span className="err-code-pill">{iss.codeBadge}</span>
                      <span className="mono muted">
                        {tr ? `Satır ${iss.line}` : `Line ${iss.line}`}
                      </span>
                    </div>
                    <div className="card-heading">{iss.title}</div>
                    <p className="card-desc">{iss.detail}</p>
                    <div className="diag-fix-note">{iss.fix}</div>
                    {iss.twinFile && (
                      <button
                        type="button"
                        className="inline-btn"
                        style={{ marginTop: 7 }}
                        onClick={(e) => {
                          e.stopPropagation();
                          switchFile(iss.twinFile!, iss.twinLine ?? 1);
                        }}
                      >
                        {tr ? `İkiz Dosyayı Aç (${iss.twinFile}:${iss.twinLine}) →` : `Open Twin (${iss.twinFile}:${iss.twinLine}) →`}
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )
          ) : allIssues.length === 0 ? (
            <div className="empty-note">{s.editorNoProjectIssues}</div>
          ) : (
            <div className="card-list">
              {allIssues.map((iss) => (
                <div
                  key={iss.id}
                  className={`list-card sev-${iss.severity}`}
                  onClick={() => {
                    if (iss.file === activeFile) {
                      scrollToLine(iss.line);
                    } else {
                      switchFile(iss.file, iss.line);
                    }
                  }}
                >
                  <div className="card-top">
                    <span className="err-code-pill">{iss.codeBadge}</span>
                    <span className="mono muted">
                      {iss.file}:{iss.line}
                    </span>
                  </div>
                  <div className="card-heading">{iss.title}</div>
                  <p className="card-desc">{iss.detail}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
