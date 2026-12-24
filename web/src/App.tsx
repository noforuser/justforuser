import { useCallback, useEffect, useMemo, useState } from "react";
import { AboutModal, WelcomeBanner } from "./AboutModal";
import { AuthGate, SecurityView } from "./AuthViews";
import { CodeEditorView, collectProjectDiagnostics } from "./CodeEditorView";
import { ColorPanel } from "./ColorPanel";
import { Graph } from "./Graph";
import { EmptyWorkspaceHub, ImportModal } from "./ImportModal";
import { DiffShieldPanel, WhatIfSandboxPanel } from "./RefactorView";
import {
  applyCategoryCssVars,
  type CategoryColorKey,
  type CategoryColors,
  describeNode,
  describeSemanticRole,
  explainClone,
  explainEdge,
  explainWarning,
  getKindMeta,
  getLayerMeta,
  getRiskMeta,
  getSeverityLabel,
  loadCategoryColors,
  resolveLocale,
  saveCategoryColors,
  t,
} from "./i18n";
import {
  BrandMark,
  IconAudit,
  IconChevron,
  IconClose,
  IconCode,
  IconEdit,
  IconFolder,
  IconGlobe,
  IconImport,
  IconInfo,
  IconLock,
  IconMap,
  IconPalette,
  IconRefresh,
  IconSearch,
  IconTwins,
  IconWave,
} from "./Icons";
import { buildIndex, computeImpact, type GraphIndex } from "./impact";
import { diagnoseWaveFailure } from "./waveDiagnostics";
import type {
  AnalysisData,
  AuthStatus,
  GNode,
  ImpactResult,
  LangPref,
  Locale,
  Snippet,
  UserProfile,
} from "./types";

type MainView = "map" | "simulator" | "editor" | "twins" | "audit" | "security";
type LeftTab = "tree" | "warnings" | "twins" | "hotspots";
type RightTab = "impact" | "code";

const LAYERS = ["config", "database", "backend", "frontend"] as const;

function sevOrder(s: string) {
  return s === "high" ? 0 : s === "medium" ? 1 : 2;
}

const LICENSE_SEEN_KEY = "jfu_desktop_license_seen_v04";

function readLicenseSeen(): boolean {
  try {
    return localStorage.getItem(LICENSE_SEEN_KEY) === "1";
  } catch {
    return false;
  }
}

function readStoredLangPref(): LangPref {
  try {
    const v = localStorage.getItem("jfu_lang_pref");
    if (v === "tr" || v === "en" || v === "auto") return v;
  } catch {
    // ignore
  }
  return "en";
}

export default function App() {
  const isLive = !window.__JFU_DATA__;
  const [authStatus, setAuthStatus] = useState<AuthStatus | null>(
    isLive ? null : { auth_required: false, has_users: false, user: null, client_type: null, oauth: { github: false, google: false } },
  );
  const [langPref, setLangPref] = useState<LangPref>(readStoredLangPref);
  const locale: Locale = resolveLocale(langPref);

  const [data, setData] = useState<AnalysisData | null>(window.__JFU_DATA__ ?? null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const [view, setView] = useState<MainView>("map");
  const [leftTab, setLeftTab] = useState<LeftTab>("tree");
  const [rightTab, setRightTab] = useState<RightTab>("impact");

  const [selected, setSelected] = useState<string | null>(null);
  const [activeCloneIdx, setActiveCloneIdx] = useState<number>(0);
  const [editorFile, setEditorFile] = useState<string | null>(null);
  const [editorLine, setEditorLine] = useState<number | null>(null);

  const [kinds, setKinds] = useState<Set<string>>(new Set(["func", "route", "table", "env"]));
  const [layers, setLayers] = useState<Set<string>>(new Set(LAYERS));
  const [showClones, setShowClones] = useState(true);
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({
    frontend: true,
    backend: true,
    database: true,
    config: true,
  });

  const [query, setQuery] = useState("");
  const [simFilter, setSimFilter] = useState<string>("all");
  const [importOpen, setImportOpen] = useState(false);
  const [projectErr, setProjectErr] = useState<string | null>(null);
  const [snippetCache, setSnippetCache] = useState<Record<string, Snippet>>(window.__JFU_DATA__?.snippets ?? {});

  const [categoryColors, setCategoryColors] = useState<CategoryColors>(loadCategoryColors);
  const colors = categoryColors;
  const [colorPanel, setColorPanel] = useState<{ focus: CategoryColorKey | null } | null>(null);
  const [aboutOpen, setAboutOpen] = useState(false);
  const [licenseSeen, setLicenseSeen] = useState(readLicenseSeen);
  const isDesktop = Boolean(authStatus?.desktop_mode);

  useEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);

  useEffect(() => {
    applyCategoryCssVars(categoryColors);
    saveCategoryColors(categoryColors);
  }, [categoryColors]);

  const closeColorPanel = useCallback(() => setColorPanel(null), []);
  const closeAbout = useCallback(() => setAboutOpen(false), []);
  const openColorPanel = (focus: CategoryColorKey | null) => {
    setImportOpen(false);
    setColorPanel({ focus });
  };

  const acceptLicense = () => {
    setLicenseSeen(true);
    try {
      localStorage.setItem(LICENSE_SEEN_KEY, "1");
    } catch {
      // ignore
    }
  };

  const changeLangPref = async (next: LangPref) => {
    setLangPref(next);
    try {
      localStorage.setItem("jfu_lang_pref", next);
    } catch {
      // ignore
    }
    if (isLive && authStatus?.user) {
      await fetch("/api/auth/preferences", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preferred_lang: next }),
      }).catch(() => {});
    }
  };

  const loadAnalysis = useCallback(async (rescan = false) => {
    setLoading(true);
    try {
      if (rescan) await fetch("/api/rescan", { method: "POST" });
      const res = await fetch("/api/analysis");
      if (res.status === 401) {
        const st = await fetch("/api/auth/status").then((r) => r.json());
        setAuthStatus(st);
        setData(null);
        return;
      }
      if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
      const next: AnalysisData = await res.json();
      setData(next);
      setSnippetCache(next.snippets ?? {});
      setError(null);
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!isLive) return;
    (async () => {
      try {
        const r = await fetch("/api/auth/status");
        const st: AuthStatus = await r.json();
        setAuthStatus(st);
        if (st.user?.preferred_lang && st.user.preferred_lang !== "auto") {
          setLangPref(st.user.preferred_lang);
        }
        if (!st.auth_required || st.user) {
          await loadAnalysis(false);
        }
      } catch (e) {
        setError(String(e));
      }
    })();
  }, [isLive, loadAnalysis]);

  const handleAuthenticated = async (user: UserProfile) => {
    setAuthStatus((prev) =>
      prev ? { ...prev, has_users: true, user } : { auth_required: true, has_users: true, user, client_type: "web", oauth: { github: false, google: false } },
    );
    if (user.preferred_lang && user.preferred_lang !== "auto") {
      setLangPref(user.preferred_lang);
    }
    await loadAnalysis(false);
  };

  const handleLogout = async () => {
    await fetch("/api/auth/logout", { method: "POST" });
    const st: AuthStatus = await fetch("/api/auth/status").then((r) => r.json());
    setAuthStatus(st);
    setData(null);
    setView("map");
  };

  const scanGithubRepo = async (repoUrl: string) => {
    if (!repoUrl.trim()) return;
    setLoading(true);
    setProjectErr(null);
    try {
      const r = await fetch("/api/github-scan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ repo: repoUrl.trim() }),
      });
      if (!r.ok) {
        const msg = await r.json().catch(() => ({ detail: r.statusText }));
        throw new Error(msg.detail ?? r.statusText);
      }
      setSelected(null);
      setActiveCloneIdx(0);
      setImportOpen(false);
      setView("map");
      await loadAnalysis(false);
    } catch (e) {
      setProjectErr(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const switchProject = async (path: string) => {
    if (!path.trim()) return;
    setLoading(true);
    setProjectErr(null);
    try {
      const r = await fetch("/api/project", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: path.trim() }),
      });
      if (!r.ok) {
        const msg = await r.json().catch(() => ({ detail: r.statusText }));
        throw new Error(msg.detail ?? "Directory error");
      }
      setSelected(null);
      setActiveCloneIdx(0);
      setImportOpen(false);
      setView("map");
      await loadAnalysis(false);
    } catch (e) {
      setProjectErr(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const importZipFile = async (file: File) => {
    setLoading(true);
    setProjectErr(null);
    try {
      const buf = await file.arrayBuffer();
      const r = await fetch("/api/import-zip", {
        method: "POST",
        headers: {
          "Content-Type": "application/zip",
          "X-Filename": encodeURIComponent(file.name),
        },
        body: buf,
      });
      if (!r.ok) {
        const msg = await r.json().catch(() => ({ detail: r.statusText }));
        throw new Error(msg.detail ?? "ZIP import failed");
      }
      setSelected(null);
      setActiveCloneIdx(0);
      setImportOpen(false);
      setView("map");
      await loadAnalysis(false);
    } catch (e) {
      setProjectErr(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const closeProject = async () => {
    setLoading(true);
    setProjectErr(null);
    try {
      await fetch("/api/project/close", { method: "POST" });
      setSelected(null);
      setActiveCloneIdx(0);
      setView("map");
      await loadAnalysis(false);
    } catch (e) {
      setProjectErr(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const browseFolder = async () => {
    setProjectErr(null);
    try {
      const r = await fetch("/api/desktop/pick-folder", { method: "POST" });
      const body = await r.json().catch(() => ({ detail: r.statusText }));
      if (!r.ok) throw new Error(body.detail ?? t(locale).browseFolderError);
      if (body.path) await switchProject(body.path);
    } catch (e) {
      setProjectErr(e instanceof Error ? e.message : String(e));
    }
  };

  const ensureSnippet = useCallback(
    async (nodeId: string) => {
      if (snippetCache[nodeId] || !isLive) return;
      try {
        const r = await fetch(`/api/snippet?node=${encodeURIComponent(nodeId)}&context=2`);
        if (r.ok) {
          const s: Snippet = await r.json();
          setSnippetCache((prev) => ({ ...prev, [nodeId]: s }));
        }
      } catch {
        // ignore
      }
    },
    [snippetCache, isLive],
  );

  useEffect(() => {
    if (selected) ensureSnippet(selected);
  }, [selected, ensureSnippet]);

  useEffect(() => {
    const c = data?.clones[activeCloneIdx];
    if (c) {
      ensureSnippet(c.a);
      ensureSnippet(c.b);
    }
  }, [data, activeCloneIdx, ensureSnippet]);

  const idx: GraphIndex | null = useMemo(() => (data ? buildIndex(data) : null), [data]);

  const impact: ImpactResult | null = useMemo(
    () => (data && idx && selected && idx.nodes.has(selected) ? computeImpact(data, idx, selected) : null),
    [data, idx, selected],
  );

  const searchHits = useMemo(() => {
    if (!data || !query.trim()) return [];
    const q = query.toLowerCase();
    return data.nodes
      .filter((n) => n.label.toLowerCase().includes(q) || (n.file ?? "").toLowerCase().includes(q))
      .slice(0, 12);
  }, [data, query]);

  const editorIssueCount = useMemo(
    () => (data && !data.empty ? collectProjectDiagnostics(data, locale).length : 0),
    [data, locale],
  );

  const str = t(locale);
  const kindMeta = getKindMeta(locale);
  const layerMeta = getLayerMeta(locale, colors);

  const overlays = (
    <>
      {aboutOpen && <AboutModal locale={locale} isLive={isLive} isDesktop={isDesktop} onClose={closeAbout} />}
      {isDesktop && !licenseSeen && !aboutOpen && (
        <WelcomeBanner locale={locale} onView={() => setAboutOpen(true)} onAccept={acceptLicense} />
      )}
    </>
  );

  if (error) {
    return (
      <div className="state-screen">
        <div className="state-box">
          <h2>justforuser</h2>
          <p>{error}</p>
        </div>
      </div>
    );
  }

  if (isLive && authStatus && authStatus.auth_required && !authStatus.user) {
    return (
      <>
        <AuthGate
          status={authStatus}
          locale={locale}
          langPref={langPref}
          onChangeLang={changeLangPref}
          onAuthenticated={handleAuthenticated}
          onOpenAbout={() => setAboutOpen(true)}
        />
        {overlays}
      </>
    );
  }

  if (!data || !idx) {
    return (
      <div className="state-screen">
        <div className="state-box">{str.scanning}</div>
      </div>
    );
  }

  const isEmpty = Boolean(data.empty) || !data.root;
  const node = (id: string) => idx.nodes.get(id);
  const rootName = data.root.replace(/\\/g, "/").split("/").filter(Boolean).pop() ?? data.root;

  const importProps = {
    locale,
    isDesktop,
    publicDemo: Boolean(authStatus?.public_demo),
    loading,
    error: projectErr,
    presets: data.presets,
    onBrowseFolder: browseFolder,
    onImportZip: importZipFile,
    onImportPath: switchProject,
    onImportGithub: scanGithubRepo,
  };

  const selectNode = (id: string | null, switchToMap = false) => {
    setSelected(id);
    if (switchToMap) setView("map");
    if (id) {
      const n = idx.nodes.get(id);
      if (n && !kinds.has(n.kind)) setKinds(new Set([...kinds, n.kind]));
      if (n?.layer && !layers.has(n.layer)) setLayers(new Set([...layers, n.layer]));
    }
  };

  const openInEditor = (file: string | null | undefined, line?: number | null) => {
    if (!file) return;
    setEditorFile(file);
    setEditorLine(line ?? 1);
    setView("editor");
  };

  const openTwinPair = (a: string, b: string) => {
    const found = data.clones.findIndex((c) => (c.a === a && c.b === b) || (c.a === b && c.b === a));
    if (found >= 0) setActiveCloneIdx(found);
    setView("twins");
  };

  const toggleKind = (k: string) => {
    const next = new Set(kinds);
    next.has(k) ? next.delete(k) : next.add(k);
    setKinds(next);
  };

  return (
    <div className="shell">
      {/* ======================== TOP BAR ======================== */}
      <header className="topbar">
        <div className="topbar-left">
          <div className="brand-lockup">
            <span className="brand-icon"><BrandMark /></span>
            <span className="brand-name">justforuser</span>
          </div>

          {isLive && (
            <button
              type="button"
              className="import-cta-btn"
              onClick={() => {
                setColorPanel(null);
                setProjectErr(null);
                setImportOpen(true);
              }}
              disabled={loading}
            >
              <IconImport />
              <span>{str.importProjectBtn}</span>
            </button>
          )}

          {!isEmpty && (
            <div className="active-project-chip" title={data.root}>
              <button
                type="button"
                className="active-project-main"
                onClick={() => {
                  if (!isLive) return;
                  setColorPanel(null);
                  setProjectErr(null);
                  setImportOpen(true);
                }}
              >
                <IconFolder />
                <span className="project-name">{rootName}</span>
              </button>
              {isLive && !authStatus?.public_demo && (
                <button
                  type="button"
                  className="active-project-close"
                  onClick={() => void closeProject()}
                  title={str.closeProjectBtn}
                  aria-label={str.closeProjectBtn}
                >
                  <IconClose />
                </button>
              )}
            </div>
          )}
        </div>

        <nav className="main-tabs">
          <button
            className={view === "map" ? "nav-tab active" : "nav-tab"}
            onClick={() => setView("map")}
            disabled={isEmpty}
          >
            <IconMap />
            <span>{str.navMap}</span>
          </button>
          <button
            className={view === "simulator" ? "nav-tab active" : "nav-tab"}
            onClick={() => setView("simulator")}
            disabled={isEmpty}
          >
            <IconWave />
            <span>{str.navSimulator}</span>
          </button>
          <button
            className={view === "editor" ? "nav-tab active" : "nav-tab"}
            onClick={() => setView("editor")}
            disabled={isEmpty}
          >
            <IconEdit />
            <span>{str.navEditor}</span>
            {!isEmpty && editorIssueCount > 0 && <span className="tab-count alert">{editorIssueCount}</span>}
          </button>
          <button
            className={view === "twins" ? "nav-tab active" : "nav-tab"}
            onClick={() => setView("twins")}
            disabled={isEmpty}
          >
            <IconTwins />
            <span>{str.navTwins}</span>
            {!isEmpty && data.clones.length > 0 && <span className="tab-count alert">{data.clones.length}</span>}
          </button>
          <button
            className={view === "audit" ? "nav-tab active" : "nav-tab"}
            onClick={() => setView("audit")}
            disabled={isEmpty}
          >
            <IconAudit />
            <span>{str.navAudit}</span>
            {!isEmpty && data.warnings.length > 0 && <span className="tab-count">{data.warnings.length}</span>}
          </button>
          {isLive && authStatus?.user && authStatus.user.role !== "demo" && (
            <button className={view === "security" ? "nav-tab active" : "nav-tab"} onClick={() => setView("security")}>
              <IconLock />
              <span>{authStatus.user.role === "admin" ? str.navSecurity : str.navAccount}</span>
            </button>
          )}
        </nav>

        <div className="topbar-right">
          {isLive && authStatus?.user?.role === "demo" && (
            <button className="btn-ghost" onClick={handleLogout}>
              {str.signOut}
            </button>
          )}
          <div className="lang-pill">
            <IconGlobe />
            <select
              value={langPref}
              onChange={(e) => changeLangPref(e.target.value as LangPref)}
              aria-label="Language"
            >
              <option value="en">EN</option>
              <option value="tr">TR</option>
              <option value="auto">Auto ({locale.toUpperCase()})</option>
            </select>
          </div>
          {isLive && !isEmpty && (
            <button className="btn-ghost" onClick={() => loadAnalysis(true)} disabled={loading}>
              <IconRefresh />
              <span className="btn-label">{loading ? str.scanning : str.rescan}</span>
            </button>
          )}
          <div className="color-anchor">
            <button
              className="btn-ghost"
              onClick={() => (colorPanel ? closeColorPanel() : openColorPanel(null))}
              title={str.colorsTitle}
              aria-label={str.colorsTitle}
              aria-expanded={colorPanel !== null}
            >
              <IconPalette />
              <span className="btn-label">{str.colorsTitle}</span>
            </button>
            {colorPanel && (
              <ColorPanel
                locale={locale}
                colors={colors}
                focusKey={colorPanel.focus}
                onChange={setCategoryColors}
                onClose={closeColorPanel}
              />
            )}
          </div>
          <button
            className="btn-ghost"
            onClick={() => setAboutOpen(true)}
            title={str.aboutTitle}
            aria-label={str.aboutTitle}
          >
            <IconInfo />
            <span className="about-badge mono">0.4.0 · MIT</span>
          </button>
        </div>
      </header>

      {/* ======================== CLEAN BLANK-SLATE WORKSPACE ======================== */}
      {isEmpty && view !== "security" && <EmptyWorkspaceHub {...importProps} />}

      {/* ======================== VIEW 1: MAP ======================== */}
      {!isEmpty && view === "map" && (
        <div className="workspace-map">
          <aside className="sidebar-left">
            <div className="search-box">
              <IconSearch />
              <input
                placeholder={str.searchPlaceholder}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              {searchHits.length > 0 && (
                <ul className="search-dropdown">
                  {searchHits.map((n) => (
                    <li
                      key={n.id}
                      onClick={() => {
                        selectNode(n.id);
                        setQuery("");
                      }}
                    >
                      <LayerDot colors={colors} layer={n.layer} kind={n.kind} />
                      <span className="hit-label">{n.label}</span>
                      <span className="hit-kind">{kindMeta[n.kind]?.badge ?? n.kind}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="subtabs">
              <button className={leftTab === "tree" ? "on" : ""} onClick={() => setLeftTab("tree")}>
                {str.subLayers}
              </button>
              <button className={leftTab === "warnings" ? "on" : ""} onClick={() => setLeftTab("warnings")}>
                {str.subFindings} {data.warnings.length > 0 && <em>{data.warnings.length}</em>}
              </button>
              <button className={leftTab === "twins" ? "on" : ""} onClick={() => setLeftTab("twins")}>
                {str.subTwins} {data.clones.length > 0 && <em>{data.clones.length}</em>}
              </button>
              <button className={leftTab === "hotspots" ? "on" : ""} onClick={() => setLeftTab("hotspots")}>
                {str.subHotspots}
              </button>
            </div>

            <div className="sidebar-scroll">
              {leftTab === "tree" && (
                <div className="layer-tree">
                  {LAYERS.map((layerKey) => {
                    const meta = layerMeta[layerKey];
                    const items = data.nodes
                      .filter((n) => n.layer === layerKey && n.kind !== "file" && n.kind !== "column")
                      .sort((a, b) => b.dependents - a.dependents || a.label.localeCompare(b.label));
                    if (items.length === 0) return null;
                    const open = openGroups[layerKey] ?? true;
                    return (
                      <div key={layerKey} className="tree-section">
                        <button
                          className="tree-head"
                          onClick={() => setOpenGroups((g) => ({ ...g, [layerKey]: !open }))}
                        >
                          <IconChevron open={open} />
                          <span
                            role="button"
                            tabIndex={0}
                            data-color-trigger="1"
                            className="swatch swatch-btn"
                            style={{ background: meta.color }}
                            title={`${str.colorsCustomize}: ${meta.short}`}
                            onClick={(e) => {
                              e.stopPropagation();
                              openColorPanel(layerKey);
                            }}
                            onKeyDown={(e) => {
                              if (e.key === "Enter" || e.key === " ") {
                                e.preventDefault();
                                e.stopPropagation();
                                openColorPanel(layerKey);
                              }
                            }}
                          />
                          <span>{meta.short}</span>
                          <span className="tree-count">{items.length}</span>
                        </button>
                        {open && (
                          <div className="tree-items">
                            {items.map((n) => (
                              <button
                                key={n.id}
                                className={selected === n.id ? "tree-row selected" : "tree-row"}
                                onClick={() => selectNode(n.id)}
                              >
                                <span className="kind-code">{kindMeta[n.kind]?.badge}</span>
                                <span className="row-name">{n.label}</span>
                                {n.dependents > 0 && <span className="dep-pill">{n.dependents}</span>}
                              </button>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {leftTab === "warnings" && (
                <div className="card-list">
                  {data.warnings.length === 0 ? (
                    <div className="empty-note">{str.noWarnings}</div>
                  ) : (
                    [...data.warnings]
                      .sort((a, b) => sevOrder(a.severity) - sevOrder(b.severity))
                      .map((w, i) => {
                        const ex = explainWarning(locale, w);
                        return (
                          <div
                            key={i}
                            className={`list-card sev-${w.severity}`}
                            onClick={() => (w.node ? selectNode(w.node) : setView("audit"))}
                          >
                            <div className="card-top">
                              <span className={`sev-tag ${w.severity}`}>{getSeverityLabel(locale, w.severity)}</span>
                              <span className="link-hint">{str.inspectArrow}</span>
                            </div>
                            <div className="card-heading">{ex.title}</div>
                            <p className="card-desc">{ex.what}</p>
                          </div>
                        );
                      })
                  )}
                </div>
              )}

              {leftTab === "twins" && (
                <div className="card-list">
                  {data.clones.length === 0 ? (
                    <div className="empty-note">{str.noTwins}</div>
                  ) : (
                    data.clones.map((c, i) => {
                      const na = node(c.a);
                      const nb = node(c.b);
                      const info = explainClone(locale, c, na, nb);
                      return (
                        <div key={i} className="list-card" onClick={() => selectNode(c.a)}>
                          <div className="card-top">
                            <span className={c.kind === "cross-language" ? "sev-tag high" : "sev-tag medium"}>
                              {info.badge}
                            </span>
                            <button
                              className="inline-btn"
                              onClick={(e) => {
                                e.stopPropagation();
                                setActiveCloneIdx(i);
                                setView("twins");
                              }}
                            >
                              {str.compareBtn}
                            </button>
                          </div>
                          <div className="twin-pair-names">
                            <div>
                              <LayerDot colors={colors} layer={na?.layer ?? null} kind={na?.kind} />
                              <b>{na?.label}</b>
                              <span className="mono muted"> {na?.file}</span>
                            </div>
                            <div>
                              <LayerDot colors={colors} layer={nb?.layer ?? null} kind={nb?.kind} />
                              <b>{nb?.label}</b>
                              <span className="mono muted"> {nb?.file}</span>
                            </div>
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              )}

              {leftTab === "hotspots" && (
                <div className="card-list">
                  <div className="section-caption">{str.hotspotsCaption}</div>
                  {data.hotspots.map((h) => {
                    const max = Math.max(1, data.hotspots[0]?.dependents ?? 1);
                    const pct = Math.round((h.dependents / max) * 100);
                    return (
                      <button
                        key={h.id}
                        className={selected === h.id ? "hotspot-row selected" : "hotspot-row"}
                        onClick={() => selectNode(h.id)}
                      >
                        <div className="hs-top">
                          <LayerDot colors={colors} layer={h.layer} kind={h.kind} />
                          <span className="hs-name">{h.label}</span>
                          <span className="hs-num">
                            {h.dependents} {str.dependentsSuffix}
                          </span>
                        </div>
                        <div className="hs-bar">
                          <div style={{ width: `${pct}%` }} />
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          </aside>

          <Graph
            data={data}
            locale={locale}
            visibleKinds={kinds}
            visibleLayers={layers}
            showClones={showClones}
            colors={colors}
            onCustomizeColor={openColorPanel}
            selected={selected}
            impact={impact}
            onSelect={(id) => selectNode(id)}
            onToggleKind={toggleKind}
            onToggleClones={() => setShowClones((v) => !v)}
          />

          <aside className="sidebar-right">
            {selected && impact && node(selected) ? (
              <InspectorPanel
                colors={colors}
                locale={locale}
                target={node(selected)!}
                impact={impact}
                node={node}
                rightTab={rightTab}
                setRightTab={setRightTab}
                snippet={snippetCache[selected]}
                onSelect={(id) => selectNode(id)}
                onOpenTwin={openTwinPair}
                onOpenEditor={openInEditor}
                onClear={() => setSelected(null)}
              />
            ) : (
              <OverviewGuide
                colors={colors}
                locale={locale}
                data={data}
                onSelect={(id) => selectNode(id)}
                onSwitchView={setView}
                onCustomizeColor={openColorPanel}
              />
            )}
          </aside>
        </div>
      )}

      {/* ======================== VIEW 2: SIMULATOR ======================== */}
      {!isEmpty && view === "simulator" && (
        <SimulatorView
          colors={colors}
          locale={locale}
          isLive={isLive}
          data={data}
          idx={idx}
          selected={selected}
          simFilter={simFilter}
          setSimFilter={setSimFilter}
          snippets={snippetCache}
          ensureSnippet={ensureSnippet}
          onSelect={(id) => setSelected(id)}
          onOpenInMap={(id) => selectNode(id, true)}
          onOpenTwin={openTwinPair}
          onOpenEditor={openInEditor}
        />
      )}

      {/* ======================== VIEW 2B: CODE EDITOR & DIAGNOSTICS ======================== */}
      {!isEmpty && view === "editor" && (
        <CodeEditorView
          colors={colors}
          locale={locale}
          isLive={isLive}
          publicDemo={Boolean(authStatus?.public_demo)}
          data={data}
          targetFile={editorFile}
          targetLine={editorLine}
          onSelectTarget={(file, ln) => {
            setEditorFile(file);
            setEditorLine(ln ?? null);
          }}
          onSaved={() => loadAnalysis(false)}
        />
      )}

      {/* ======================== VIEW 3: TWINS STUDIO ======================== */}
      {!isEmpty && view === "twins" && (
        <TwinsStudioView
          colors={colors}
          locale={locale}
          data={data}
          node={node}
          activeIdx={activeCloneIdx}
          setActiveIdx={setActiveCloneIdx}
          snippets={snippetCache}
          onOpenInMap={(id) => selectNode(id, true)}
          onOpenEditor={openInEditor}
        />
      )}

      {/* ======================== VIEW 4: AUDIT REPORT ======================== */}
      {!isEmpty && view === "audit" && (
        <AuditReportView
          colors={colors}
          locale={locale}
          data={data}
          node={node}
          onSelectInMap={(id) => selectNode(id, true)}
          onOpenTwins={() => setView("twins")}
          onOpenEditor={openInEditor}
        />
      )}

      {/* ======================== VIEW 5: ACCOUNT & SECURITY LOGS ======================== */}
      {view === "security" && authStatus?.user && (
        <SecurityView
          user={authStatus.user}
          locale={locale}
          langPref={langPref}
          onChangeLang={changeLangPref}
          onLogout={handleLogout}
        />
      )}
      {importOpen && <ImportModal {...importProps} onClose={() => setImportOpen(false)} />}
      {overlays}
    </div>
  );
}

/* ============================================================================
   SUBCOMPONENTS
   ============================================================================ */

function LayerDot({ layer, kind, colors }: { layer: string | null; kind?: string; colors: CategoryColors }) {
  const color = kind === "route" ? colors.route : (colors as Record<string, string>)[layer ?? ""] ?? "#8a919e";
  return <i className="swatch" style={{ background: color }} />;
}

function OverviewGuide({
  colors,
  locale,
  data,
  onSelect,
  onSwitchView,
  onCustomizeColor,
}: {
  colors: CategoryColors;
  locale: Locale;
  data: AnalysisData;
  onSelect: (id: string) => void;
  onSwitchView: (v: MainView) => void;
  onCustomizeColor: (k: CategoryColorKey) => void;
}) {
  const s = t(locale);
  const layerMeta = getLayerMeta(locale, colors);
  const sampleColumn = data.nodes.find((n) => n.kind === "column");
  const sampleCloneFn = data.clones[0]?.a;
  const sampleEnv = data.nodes.find((n) => n.kind === "env" && n.dependents > 0);

  return (
    <div className="guide-panel">
      <div className="guide-header">
        <span className="eyebrow">{s.guideEyebrow}</span>
        <h3>{s.guideTitle}</h3>
        <p>{s.guideBody}</p>
      </div>

      <div className="guide-section">
        <div className="section-title">{s.quickScenarios}</div>
        <div className="scenario-list">
          {sampleCloneFn && (
            <button className="scenario-btn" onClick={() => onSelect(sampleCloneFn)}>
              <span className="sc-tag">{s.sc1Tag}</span>
              <b>{s.sc1Title}</b>
              <span>{s.sc1Body}</span>
            </button>
          )}
          {sampleColumn && (
            <button className="scenario-btn" onClick={() => onSelect(sampleColumn.id)}>
              <span className="sc-tag">{s.sc2Tag}</span>
              <b>{s.sc2Title(sampleColumn.label)}</b>
              <span>{s.sc2Body}</span>
            </button>
          )}
          {sampleEnv && (
            <button className="scenario-btn" onClick={() => onSelect(sampleEnv.id)}>
              <span className="sc-tag">{s.sc3Tag}</span>
              <b>{s.sc3Title(sampleEnv.label)}</b>
              <span>{s.sc3Body}</span>
            </button>
          )}
        </div>
      </div>

      <div className="guide-section">
        <div className="section-title">{s.layerSummaryTitle}</div>
        <div className="layer-explain-list">
          {Object.entries(layerMeta).map(([k, m]) => {
            const count = data.nodes.filter((n) => n.layer === k && n.kind !== "file").length;
            return (
              <div key={k} className="layer-explain-row">
                <div className="le-head">
                  <button
                    type="button"
                    data-color-trigger="1"
                    className="swatch swatch-btn"
                    style={{ background: m.color }}
                    title={`${s.colorsCustomize}: ${m.short}`}
                    onClick={() => onCustomizeColor(k as CategoryColorKey)}
                  />
                  <b>{m.label}</b>
                  <span className="muted">
                    {count} {s.itemsSuffix}
                  </span>
                </div>
                <p>{m.desc}</p>
              </div>
            );
          })}
        </div>
      </div>

      <div className="guide-footer">
        <button className="btn-secondary full" onClick={() => onSwitchView("audit")}>
          {s.openFullAudit}
        </button>
      </div>
    </div>
  );
}

function InspectorPanel({
  colors,
  locale,
  target,
  impact,
  node,
  rightTab,
  setRightTab,
  snippet,
  onSelect,
  onOpenTwin,
  onOpenEditor,
  onClear,
}: {
  colors: CategoryColors;
  locale: Locale;
  target: GNode;
  impact: ImpactResult;
  node: (id: string) => GNode | undefined;
  rightTab: RightTab;
  setRightTab: (t: RightTab) => void;
  snippet?: Snippet;
  onSelect: (id: string) => void;
  onOpenTwin: (a: string, b: string) => void;
  onOpenEditor: (file: string | null | undefined, line?: number | null) => void;
  onClear: () => void;
}) {
  const s = t(locale);
  const kindMeta = getKindMeta(locale);
  const layerMeta = getLayerMeta(locale, colors);
  const riskMeta = getRiskMeta(locale, impact.risk);
  const semRole = describeSemanticRole(locale, target);

  const grouped = new Map<string, typeof impact.affected>();
  for (const a of impact.affected) {
    const l = node(a.id)?.layer ?? "other";
    if (!grouped.has(l)) grouped.set(l, []);
    grouped.get(l)!.push(a);
  }

  return (
    <div className="inspector">
      <div className="insp-head">
        <div className="insp-toprow">
          <span className="kind-pill">
            <LayerDot colors={colors} layer={target.layer} kind={target.kind} />
            {kindMeta[target.kind]?.singular ?? target.kind}
          </span>
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            {target.file && (
              <button
                type="button"
                className="inline-btn"
                onClick={() => onOpenEditor(target.file, target.line ?? 1)}
              >
                {s.openInEditorBtn}
              </button>
            )}
            <button className="close-btn" onClick={onClear}>
              {s.clearSelection}
            </button>
          </div>
        </div>
        <h3 className="insp-title">{target.label}</h3>
        <p className="insp-desc">{describeNode(locale, target)}</p>
        {semRole && (
          <div className="ast-proof-box">
            <div className="ast-proof-top">
              <span className="ast-proof-kicker">{semRole.title}:</span>
              <b>{semRole.roleLabel}</b>
            </div>
            {semRole.reasons.length > 0 && (
              <div className="ast-proof-tags">
                {semRole.reasons.map((r, i) => (
                  <span key={i} className="ast-proof-tag">
                    {r}
                  </span>
                ))}
              </div>
            )}
          </div>
        )}

        <div className="subtabs compact">
          <button className={rightTab === "impact" ? "on" : ""} onClick={() => setRightTab("impact")}>
            {s.tabImpact} ({impact.affected.length})
          </button>
          <button className={rightTab === "code" ? "on" : ""} onClick={() => setRightTab("code")}>
            <IconCode /> {s.tabSource}
          </button>
        </div>
      </div>

      {rightTab === "code" ? (
        <div className="insp-code-wrap">
          {snippet ? (
            <>
              <div className="code-meta mono">
                {snippet.file} · {s.linesLabel} {snippet.start}–{snippet.end}
              </div>
              <pre className="code-block">
                {snippet.code.split("\n").map((line, i) => (
                  <div key={i} className="code-line">
                    <span className="ln">{snippet.start + i}</span>
                    <span>{line}</span>
                  </div>
                ))}
              </pre>
            </>
          ) : (
            <div className="empty-note">{s.noSource}</div>
          )}
        </div>
      ) : (
        <div className="insp-body">
          <div className={`risk-banner ${impact.risk}`}>
            <div className="rb-top">
              <span className="rb-badge">{riskMeta.label}</span>
              <span className="rb-metrics">
                {impact.affected.length} {s.affectedWord} · {Object.keys(impact.byLayer).length} {s.layersWord} ·{" "}
                {impact.twins.length} {s.twinsWord}
              </span>
            </div>
            <p>{riskMeta.summary}</p>
          </div>

          {impact.twins.length > 0 && (
            <div className="twins-callout">
              <div className="tc-head">
                {s.forgottenTwinsTitle} ({impact.twins.length})
              </div>
              <p className="tc-explain">{s.forgottenTwinsDesc}</p>
              {impact.twins.map((tw) => {
                const tn = node(tw.twin);
                const pct = Math.round(tw.similarity * 100);
                return (
                  <div key={tw.twin} className="tc-item">
                    <div className="tc-row" onClick={() => onSelect(tw.twin)}>
                      <LayerDot colors={colors} layer={tn?.layer ?? null} kind={tn?.kind} />
                      <b>{tn?.label}</b>
                      <span className="mono muted">
                        {tn?.file}:{tn?.line}
                      </span>
                    </div>
                    <div className="tc-actions">
                      <span className="sev-tag high">
                        {locale === "tr" ? `%${pct}` : `${pct}%`}{" "}
                        {tw.kind === "cross-language"
                          ? locale === "tr"
                            ? "Diller Arası"
                            : "Cross-Language"
                          : locale === "tr"
                            ? "Yapısal İkiz"
                            : "Structural Twin"}
                      </span>
                      <button className="inline-btn" onClick={() => onOpenTwin(tw.of, tw.twin)}>
                        {s.compareSideBySide}
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {impact.affected.length === 0 ? (
            <div className="empty-note">{s.noDependents}</div>
          ) : (
            <div className="chain-groups">
              {[...grouped.entries()].map(([layerKey, items]) => {
                const lm = (layerMeta as Record<string, { label: string; color: string }>)[layerKey];
                return (
                  <div key={layerKey} className="chain-group">
                    <div className="cg-head">
                      <i className="swatch" style={{ background: lm?.color ?? "#888" }} />
                      <span>{lm?.label ?? layerKey}</span>
                      <span className="muted">({items.length})</span>
                    </div>
                    {items.map((a) => {
                      const an = node(a.id);
                      const fn = node(a.from);
                      const diag = diagnoseWaveFailure(locale, impact, a, target, node, undefined);
                      return (
                        <div key={a.id} className="chain-card" onClick={() => onSelect(a.id)}>
                          <div className="cc-top">
                            <span className="step-tag">
                              {a.depth}
                              {s.stepSuffix}
                            </span>
                            <span className="err-code-pill">{diag.errorCode}</span>
                            <b>{an?.label}</b>
                            {an?.file && an.kind !== "file" && (
                              <span className="mono muted">
                                {an.file}:{an.line}
                              </span>
                            )}
                          </div>
                          <p className="cc-reason">{explainEdge(locale, a, target.label, fn, an)}</p>
                        </div>
                      );
                    })}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* ======================== VIEW 2: SIMULATOR ======================== */

function SimulatorView({
  colors,
  locale,
  isLive,
  data,
  idx,
  selected,
  simFilter,
  setSimFilter,
  snippets,
  ensureSnippet,
  onSelect,
  onOpenInMap,
  onOpenTwin,
  onOpenEditor,
}: {
  colors: CategoryColors;
  locale: Locale;
  isLive: boolean;
  data: AnalysisData;
  idx: GraphIndex;
  selected: string | null;
  simFilter: string;
  setSimFilter: (f: string) => void;
  snippets: Record<string, Snippet>;
  ensureSnippet: (id: string) => Promise<void>;
  onSelect: (id: string) => void;
  onOpenInMap: (id: string) => void;
  onOpenTwin: (a: string, b: string) => void;
  onOpenEditor: (file: string | null | undefined, line?: number | null) => void;
}) {
  const [subMode, setSubMode] = useState<"waves" | "whatif" | "diff">("waves");
  const [inspectedWaveId, setInspectedWaveId] = useState<string | null>(null);
  const [showFileImports, setShowFileImports] = useState<boolean>(false);
  const [codeTab, setCodeTab] = useState<"affected" | "target">("affected");

  const tr = locale === "tr";
  const s = t(locale);
  const kindMeta = getKindMeta(locale);
  const layerMeta = getLayerMeta(locale, colors);
  const nodeOf = useCallback((id: string) => idx.nodes.get(id), [idx]);

  const candidates = useMemo(() => {
    return data.nodes
      .filter((n) => n.kind !== "file" && (simFilter === "all" || n.layer === simFilter || n.kind === simFilter))
      .sort((a, b) => b.dependents - a.dependents || a.label.localeCompare(b.label));
  }, [data, simFilter]);

  const activeId = selected && idx.nodes.has(selected) ? selected : candidates[0]?.id ?? null;
  const impact = useMemo(() => (activeId ? computeImpact(data, idx, activeId) : null), [data, idx, activeId]);
  const target = activeId ? idx.nodes.get(activeId) : undefined;

  // Hide redundant module-level `file` import cards when a specific symbol inside that same file is already in the chain
  const filteredAffected = useMemo(() => {
    if (!impact) return [];
    if (showFileImports) return impact.affected;
    const filesWithSymbolHit = new Set<string>();
    for (const a of impact.affected) {
      const n = idx.nodes.get(a.id);
      if (n && n.kind !== "file" && n.file) {
        filesWithSymbolHit.add(n.file);
      }
    }
    return impact.affected.filter((a) => {
      const n = idx.nodes.get(a.id);
      if (n?.kind === "file" && n.file && filesWithSymbolHit.has(n.file)) return false;
      return true;
    });
  }, [impact, idx, showFileImports]);

  const hiddenImportCount = (impact?.affected.length ?? 0) - filteredAffected.length;

  const waves = useMemo(() => {
    const map = new Map<number, NonNullable<typeof impact>["affected"]>();
    for (const a of filteredAffected) {
      if (!map.has(a.depth)) map.set(a.depth, []);
      map.get(a.depth)!.push(a);
    }
    return map;
  }, [filteredAffected]);

  const activeAffected = useMemo(() => {
    if (!filteredAffected.length) return null;
    return filteredAffected.find((a) => a.id === inspectedWaveId) ?? filteredAffected[0];
  }, [filteredAffected, inspectedWaveId]);

  useEffect(() => {
    if (activeId) void ensureSnippet(activeId);
  }, [activeId, ensureSnippet]);

  useEffect(() => {
    if (activeAffected) void ensureSnippet(activeAffected.id);
  }, [activeAffected, ensureSnippet]);

  const activeDiag = useMemo(() => {
    if (!impact || !target || !activeAffected) return null;
    return diagnoseWaveFailure(locale, impact, activeAffected, target, nodeOf, snippets[activeAffected.id]);
  }, [locale, impact, activeAffected, target, nodeOf, snippets]);

  const waveSubtitle = (depth: number) => {
    if (tr) {
      if (depth === 1) return "Doğrudan Bağımlı (İlk Kırılanlar)";
      if (depth === 2) return "Sözleşme / API Yayılımı";
      return "Dolaylı Üst Katman Etkisi";
    }
    if (depth === 1) return "Direct Dependents (First Break)";
    if (depth === 2) return "Contract / API Propagation";
    return "Downstream Ripple Effect";
  };

  return (
    <div className="sim-outer">
      <div className="sim-subnav">
        <div className="seg">
          <button className={subMode === "waves" ? "on" : ""} onClick={() => setSubMode("waves")}>
            {locale === "tr" ? "Yayılım Dalgaları" : "Blast Waves"}
          </button>
          <button className={subMode === "whatif" ? "on" : ""} onClick={() => setSubMode("whatif")}>
            {locale === "tr" ? "What-If Refaktör (Sürükle-Bırak)" : "What-If Refactor (Drag & Drop)"}
          </button>
          <button className={subMode === "diff" ? "on" : ""} onClick={() => setSubMode("diff")}>
            {locale === "tr" ? "Git Diff Kalkanı" : "Git Diff Shield"}
          </button>
        </div>
      </div>

      {subMode === "whatif" ? (
        <div className="audit-scroll" style={{ height: "calc(100vh - 94px)" }}>
          <WhatIfSandboxPanel colors={colors} locale={locale} data={data} onOpenInMap={onOpenInMap} />
        </div>
      ) : subMode === "diff" ? (
        <div className="audit-scroll" style={{ height: "calc(100vh - 94px)" }}>
          <DiffShieldPanel locale={locale} isLive={isLive} onOpenInMap={onOpenInMap} />
        </div>
      ) : (
    <div className="simulator-layout" style={{ height: "calc(100vh - 94px)" }}>
      <aside className="sim-picker">
        <div className="sim-picker-head">
          <div className="section-title">{s.simPickTarget}</div>
          <div className="filter-pills-wrap">
            {[
              ["all", s.simAll],
              ["database", layerMeta.database.short],
              ["route", kindMeta.route.label],
              ["backend", layerMeta.backend.short],
              ["config", ".env"],
            ].map(([k, lbl]) => (
              <button
                key={k}
                className={simFilter === k ? "pill active" : "pill"}
                onClick={() => setSimFilter(k)}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>
        <div className="sidebar-scroll">
          {candidates.map((n) => (
            <button
              key={n.id}
              className={activeId === n.id ? "tree-row selected" : "tree-row"}
              onClick={() => onSelect(n.id)}
            >
              <LayerDot colors={colors} layer={n.layer} kind={n.kind} />
              <span className="kind-code">{kindMeta[n.kind]?.badge}</span>
              <span className="row-name">{n.label}</span>
              <span className="dep-pill">{n.dependents}</span>
            </button>
          ))}
        </div>
      </aside>

      <div className="sim-stage">
        {target && impact ? (
          <div className="sim-content">
            <div className="sim-hero">
              <div>
                <span className="eyebrow">{s.simEyebrow}</span>
                <h2>{target.label}</h2>
                <p className="muted">{describeNode(locale, target)}</p>
              </div>
              <div className="sim-hero-actions">
                <span className={`sev-tag ${impact.risk}`}>{getRiskMeta(locale, impact.risk).label}</span>
                <button className="btn-secondary" onClick={() => onOpenInMap(target.id)}>
                  {s.showInMap}
                </button>
              </div>
            </div>

            {impact.twins.length > 0 && (
              <div className="twins-callout wide">
                <div className="tc-head">{s.simTwinsHead}</div>
                <div className="sim-twins-grid">
                  {impact.twins.map((tw) => {
                    const tn = idx.nodes.get(tw.twin);
                    return (
                      <div key={tw.twin} className="sim-twin-box">
                        <div>
                          <LayerDot colors={colors} layer={tn?.layer ?? null} kind={tn?.kind} />
                          <b>{tn?.label}</b>
                          <div className="mono muted">
                            {tn?.file}:{tn?.line}
                          </div>
                        </div>
                        <button className="btn-ghost" onClick={() => onOpenTwin(tw.of, tw.twin)}>
                          %{Math.round(tw.similarity * 100)} {s.compareBtn}
                        </button>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            <div className="waves-toolbar">
              <div>
                <div className="waves-title" style={{ marginBottom: 2 }}>{s.wavesTitle}</div>
                <p className="small muted" style={{ margin: 0 }}>
                  {tr
                    ? "Herhangi bir dalga kartına tıklayarak sağdaki/alttaki panelde olası hata kodunu, kırılma zincirini ve gerçek kod satırını inceleyin."
                    : "Click any wave card to inspect its predicted error code, causal chain, and highlighted source code."}
                </p>
              </div>
              {(hiddenImportCount > 0 || showFileImports) && (
                <label className="wave-toggle-chk">
                  <input
                    type="checkbox"
                    checked={showFileImports}
                    onChange={(e) => setShowFileImports(e.target.checked)}
                  />
                  <span>
                    {tr
                      ? `Dosya düzeyi import satırlarını da göster (${hiddenImportCount || "açık"})`
                      : `Also show file-level imports (${hiddenImportCount || "on"})`}
                  </span>
                </label>
              )}
            </div>

            {waves.size === 0 ? (
              <div className="empty-note">{s.noDependents}</div>
            ) : (
              <div className="sim-waves-and-diag">
                <div className="waves-columns">
                  {[...waves.entries()].map(([depth, items]) => (
                    <div key={depth} className="wave-col">
                      <div className="wave-col-head">
                        <div>
                          <span>{s.waveLabel(depth)}</span>
                          <div className="wave-col-sub muted">{waveSubtitle(depth)}</div>
                        </div>
                        <span className="muted">{s.componentsCount(items.length)}</span>
                      </div>
                      {items.map((a) => {
                        const an = idx.nodes.get(a.id);
                        const lm = (layerMeta as Record<string, { short: string }>)[an?.layer ?? ""];
                        const cardDiag = diagnoseWaveFailure(locale, impact, a, target, nodeOf, snippets[a.id]);
                        const isInspected = activeAffected?.id === a.id;
                        return (
                          <div
                            key={a.id}
                            className={isInspected ? "wave-card active-diag" : "wave-card"}
                            onClick={() => {
                              setInspectedWaveId(a.id);
                              setCodeTab("affected");
                            }}
                          >
                            <div className="wc-toprow">
                              <div className="wc-layer">
                                <LayerDot colors={colors} layer={an?.layer ?? null} kind={an?.kind} />
                                <span>{lm?.short ?? an?.kind}</span>
                                <span className="kind-code">{kindMeta[an?.kind ?? ""]?.badge ?? an?.kind}</span>
                              </div>
                              <span className="err-code-pill">{cardDiag.errorCode}</span>
                            </div>
                            <div className="wc-title">{an?.label}</div>
                            {an?.file && (
                              <div className="mono muted">
                                {an.file}:{cardDiag.focusLine ?? an.line}
                              </div>
                            )}
                            <div className="wc-chain mono">
                              {cardDiag.chain.map((cn, ci) => (
                                <span key={cn.id}>
                                  {ci > 0 && " → "}
                                  <strong className={ci === cardDiag.chain.length - 1 ? "wc-chain-end" : ""}>
                                    {cn.label}
                                  </strong>
                                </span>
                              ))}
                            </div>
                            <div className="wc-headline">{cardDiag.headline}</div>
                            <p>{cardDiag.whatHappens}</p>
                          </div>
                        );
                      })}
                    </div>
                  ))}
                </div>

                {activeAffected && activeDiag && (
                  <div className="wave-diag-panel">
                    <div className="wd-header">
                      <div>
                        <span className="eyebrow">
                          {tr ? "SEÇİLİ KIRILMA NOKTASI & HATA TEŞHİSİ" : "SELECTED BREAKPOINT & FAILURE DIAGNOSTIC"}
                        </span>
                        <div className="wd-title-row">
                          <h3>{idx.nodes.get(activeAffected.id)?.label}</h3>
                          <span className="err-code-pill large">{activeDiag.errorCode}</span>
                          <span className="wd-stage-tag">{activeDiag.errorStage}</span>
                        </div>
                      </div>
                      <div className="wd-actions">
                        {idx.nodes.get(activeAffected.id)?.file && (
                          <button
                            type="button"
                            className="import-cta-btn"
                            onClick={() =>
                              onOpenEditor(
                                idx.nodes.get(activeAffected.id)?.file,
                                activeDiag.focusLine ?? idx.nodes.get(activeAffected.id)?.line ?? 1,
                              )
                            }
                          >
                            <span>{s.openInEditorBtn}</span>
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn-ghost"
                          onClick={() => onOpenInMap(activeAffected.id)}
                        >
                          {s.showInMap}
                        </button>
                        {activeAffected.id !== target.id && idx.nodes.get(activeAffected.id)?.kind !== "file" && (
                          <button
                            type="button"
                            className="btn-secondary"
                            onClick={() => {
                              setInspectedWaveId(null);
                              onSelect(activeAffected.id);
                            }}
                          >
                            {tr ? "Bu Bileşeni Hedef Yap ↻" : "Simulate From Here ↻"}
                          </button>
                        )}
                      </div>
                    </div>

                    <div className="wd-chain-bar">
                      <span className="wd-chain-label">
                        {tr ? "Kırılma Yayılım Yolu:" : "Causal Breakage Path:"}
                      </span>
                      <div className="wd-chain-steps">
                        {activeDiag.chain.map((cn, ci) => (
                          <span key={cn.id} className="wd-step-wrap">
                            {ci > 0 && <span className="wd-arrow">→</span>}
                            <button
                              type="button"
                              className={
                                ci === 0
                                  ? "wd-step-pill root"
                                  : ci === activeDiag.chain.length - 1
                                    ? "wd-step-pill hit"
                                    : "wd-step-pill"
                              }
                              onClick={() => onOpenInMap(cn.id)}
                            >
                              <LayerDot colors={colors} layer={cn.layer} kind={cn.kind} />
                              <span>{cn.label}</span>
                            </button>
                          </span>
                        ))}
                      </div>
                    </div>

                    <div className="wd-grid">
                      <div className="wd-explain-col">
                        <div className="wd-box danger">
                          <div className="wd-box-label">
                            {tr ? "Olası Hata Kodu & Konsol Önizlemesi" : "Predicted Error Code & Console Output"}
                          </div>
                          <pre className="wd-error-console">{activeDiag.consoleTrace}</pre>
                        </div>

                        <div className="wd-two-cards">
                          <div className="wd-box">
                            <div className="wd-box-label">
                              {tr ? "Neden Bu Hata Yaşanır?" : "Why Does This Break?"}
                            </div>
                            <p>{activeDiag.whatHappens}</p>
                          </div>
                          <div className="wd-box fix">
                            <div className="wd-box-label">
                              {tr ? "Nasıl Önlenir / Düzeltilir?" : "How to Prevent / Fix"}
                            </div>
                            <p>{activeDiag.howToFix}</p>
                          </div>
                        </div>
                      </div>

                      <div className="wd-code-col">
                        <div className="wd-code-head">
                          <div className="seg">
                            <button
                              type="button"
                              className={codeTab === "affected" ? "on" : ""}
                              onClick={() => setCodeTab("affected")}
                            >
                              {tr ? "Kırılan Kod (Etkilenen Satır)" : "Affected Code (Breakpoint)"}
                            </button>
                            <button
                              type="button"
                              className={codeTab === "target" ? "on" : ""}
                              onClick={() => setCodeTab("target")}
                            >
                              {tr ? `Değiştirilen Hedef (${target.label})` : `Modified Target (${target.label})`}
                            </button>
                          </div>
                          {(() => {
                            const activeSnip =
                              codeTab === "affected" ? snippets[activeAffected.id] : snippets[target.id];
                            return activeSnip ? (
                              <span className="mono muted small">
                                {activeSnip.file} · {s.linesLabel} {activeSnip.start}–{activeSnip.end}
                              </span>
                            ) : null;
                          })()}
                        </div>

                        {(() => {
                          const activeSnip =
                            codeTab === "affected" ? snippets[activeAffected.id] : snippets[target.id];
                          if (!activeSnip) {
                            return <div className="empty-note">{s.noSource}</div>;
                          }
                          return (
                            <pre className="code-block wd-code-block">
                              {activeSnip.code.split("\n").map((line, i) => {
                                const ln = activeSnip.start + i;
                                const isHit = codeTab === "affected" && activeDiag.hitLines.has(ln);
                                return (
                                  <div key={i} className={isHit ? "code-line hit-line" : "code-line"}>
                                    <span className="ln">{ln}</span>
                                    <span>{line}</span>
                                    {isHit && (
                                      <span className="hit-line-badge">
                                        {tr ? "← Kırılma Satırı" : "← Breakpoint"}
                                      </span>
                                    )}
                                  </div>
                                );
                              })}
                            </pre>
                          );
                        })()}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        ) : (
          <div className="empty-note">—</div>
        )}
      </div>
    </div>
      )}
    </div>
  );
}

/* ======================== VIEW 3: TWINS STUDIO ======================== */

function TwinsStudioView({
  colors,
  locale,
  data,
  node,
  activeIdx,
  setActiveIdx,
  snippets,
  onOpenInMap,
  onOpenEditor,
}: {
  colors: CategoryColors;
  locale: Locale;
  data: AnalysisData;
  node: (id: string) => GNode | undefined;
  activeIdx: number;
  setActiveIdx: (i: number) => void;
  snippets: Record<string, Snippet>;
  onOpenInMap: (id: string) => void;
  onOpenEditor: (file: string | null | undefined, line?: number | null) => void;
}) {
  const s = t(locale);
  if (data.clones.length === 0) {
    return (
      <div className="state-screen">
        <div className="state-box">
          <h3>{s.noTwins}</h3>
        </div>
      </div>
    );
  }

  const current = data.clones[Math.min(activeIdx, data.clones.length - 1)];
  const na = node(current.a);
  const nb = node(current.b);
  const info = explainClone(locale, current, na, nb);

  const renderPane = (id: string, n?: GNode) => {
    const snip = snippets[id];
    return (
      <div className="diff-pane">
        <div className="diff-pane-head">
          <div>
            <LayerDot colors={colors} layer={n?.layer ?? null} kind={n?.kind} />
            <b>{n?.label}</b>
            <span className="mono muted">
              {" "}
              · {n?.file}:{n?.line}
            </span>
          </div>
          <div style={{ display: "flex", gap: 6 }}>
            {n?.file && (
              <button className="inline-btn" onClick={() => onOpenEditor(n.file, n.line ?? 1)}>
                {s.openInEditorBtn}
              </button>
            )}
            <button className="inline-btn" onClick={() => onOpenInMap(id)}>
              {s.selectInMap}
            </button>
          </div>
        </div>
        <pre className="code-block studio">
          {snip ? (
            snip.code.split("\n").map((line, i) => (
              <div key={i} className="code-line">
                <span className="ln">{snip.start + i}</span>
                <span>{line}</span>
              </div>
            ))
          ) : (
            <div className="pad muted">{s.scanning}</div>
          )}
        </pre>
      </div>
    );
  };

  return (
    <div className="twins-studio">
      <aside className="twins-sidebar">
        <div className="sim-picker-head">
          <div className="section-title">
            {s.twinsListTitle} ({data.clones.length})
          </div>
          <p className="small muted">{s.twinsListSub}</p>
        </div>
        <div className="sidebar-scroll">
          {data.clones.map((c, i) => {
            const a = node(c.a);
            const b = node(c.b);
            const ci = explainClone(locale, c, a, b);
            return (
              <button
                key={i}
                className={i === activeIdx ? "twin-select-card active" : "twin-select-card"}
                onClick={() => setActiveIdx(i)}
              >
                <div className="tsc-top">
                  <span className={c.kind === "cross-language" ? "sev-tag high" : "sev-tag medium"}>{ci.badge}</span>
                </div>
                <div className="tsc-names">
                  <span>{a?.label}</span>
                  <span className="muted">↔</span>
                  <span>{b?.label}</span>
                </div>
                <div className="mono muted small">
                  {a?.lang} / {b?.lang}
                </div>
              </button>
            );
          })}
        </div>
      </aside>

      <div className="twins-main">
        <div className="twins-explain-bar">
          <div className="teb-col">
            <span className="eyebrow">{info.badge}</span>
            <h3>{info.title}</h3>
            <p>{info.detail}</p>
          </div>
          <div className="teb-advice">
            <span className="eyebrow">{s.refactorEyebrow}</span>
            <p>{info.advice}</p>
          </div>
        </div>

        <div className="diff-grid">
          {renderPane(current.a, na)}
          {renderPane(current.b, nb)}
        </div>
      </div>
    </div>
  );
}

/* ======================== VIEW 4: AUDIT REPORT ======================== */

function AuditReportView({
  colors,
  locale,
  data,
  node,
  onSelectInMap,
  onOpenTwins,
  onOpenEditor,
}: {
  colors: CategoryColors;
  locale: Locale;
  data: AnalysisData;
  node: (id: string) => GNode | undefined;
  onSelectInMap: (id: string) => void;
  onOpenTwins: () => void;
  onOpenEditor: (file: string | null | undefined, line?: number | null) => void;
}) {
  const s = t(locale);
  const layerMeta = getLayerMeta(locale, colors);
  const sortedWarnings = [...data.warnings].sort((a, b) => sevOrder(a.severity) - sevOrder(b.severity));

  return (
    <div className="audit-scroll">
      <div className="audit-container">
        <div className="audit-header">
          <div>
            <span className="eyebrow">{s.auditEyebrow}</span>
            <h2>{s.auditTitle}</h2>
            <p className="muted">{s.auditSub}</p>
          </div>
          {data.clones.length > 0 && (
            <button className="btn-secondary" onClick={onOpenTwins}>
              {s.openTwinsStudio(data.clones.length)}
            </button>
          )}
        </div>

        <section className="audit-section">
          <h3>
            {s.findingsHeading} ({sortedWarnings.length})
          </h3>
          {sortedWarnings.length === 0 ? (
            <div className="empty-note">{s.noWarnings}</div>
          ) : (
            <div className="audit-cards">
              {sortedWarnings.map((w, i) => {
                const ex = explainWarning(locale, w);
                const linked = w.node ? node(w.node) : undefined;
                return (
                  <div key={i} className={`audit-card sev-${w.severity}`}>
                    <div className="ac-header">
                      <span className={`sev-tag ${w.severity}`}>{getSeverityLabel(locale, w.severity)}</span>
                      <h4>{ex.title}</h4>
                      {linked?.file && (
                        <button className="inline-btn" onClick={() => onOpenEditor(linked.file, linked.line ?? 1)}>
                          {s.openInEditorBtn}
                        </button>
                      )}
                      {linked && (
                        <button className="inline-btn" onClick={() => onSelectInMap(linked.id)}>
                          {s.showInMap}
                        </button>
                      )}
                    </div>
                    <div className="ac-columns">
                      <div>
                        <span className="ac-label">{s.colWhat}</span>
                        <p>{ex.what}</p>
                      </div>
                      <div>
                        <span className="ac-label">{s.colWhy}</span>
                        <p>{ex.why}</p>
                      </div>
                      <div>
                        <span className="ac-label">{s.colFix}</span>
                        <p>{ex.fix}</p>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        <section className="audit-section">
          <h3>{s.hotspotsHeading}</h3>
          <p className="muted small">{s.hotspotsSub}</p>
          <div className="audit-table">
            {data.hotspots.map((h) => {
              const max = Math.max(1, data.hotspots[0]?.dependents ?? 1);
              const n = node(h.id);
              const lm = (layerMeta as Record<string, { short: string }>)[h.layer ?? ""];
              return (
                <div key={h.id} className="at-row" onClick={() => onSelectInMap(h.id)}>
                  <div className="at-main">
                    <LayerDot colors={colors} layer={h.layer} kind={h.kind} />
                    <b>{h.label}</b>
                    <span className="mono muted">{n?.file ? `${n.file}:${n.line}` : ""}</span>
                  </div>
                  <div className="at-layer">{lm?.short ?? h.kind}</div>
                  <div className="at-bar-wrap">
                    <div className="hs-bar">
                      <div style={{ width: `${Math.round((h.dependents / max) * 100)}%` }} />
                    </div>
                    <span>
                      {h.dependents} {s.dependentsSuffix}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      </div>
    </div>
  );
}
