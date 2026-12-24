import { useCallback, useEffect, useMemo, useState } from "react";
import type { CategoryColors } from "./i18n";
import type { AnalysisData, GNode, Locale } from "./types";
import { runMergeSimulation, runMoveSimulation } from "./whatif";

interface DiffShieldData {
  changed_files: string[];
  touched_nodes: GNode[];
  affected: { id: string; label: string; kind: string; layer: string | null; file: string | null; line: number | null; depth: number }[];
  unupdated_twins: {
    modified: string;
    modified_label: string;
    modified_file: string | null;
    twin: string;
    twin_label: string;
    twin_file: string | null;
    twin_line: number | null;
    kind: string;
    similarity: number;
  }[];
  risk: "low" | "medium" | "high";
}

export function WhatIfSandboxPanel({
  locale,
  data,
  onOpenInMap,
  colors,
}: {
  locale: Locale;
  data: AnalysisData;
  onOpenInMap: (id: string) => void;
  colors: CategoryColors;
}) {
  const tr = locale === "tr";
  const funcs = useMemo(
    () => data.nodes.filter((n) => n.kind === "func").sort((a, b) => b.dependents - a.dependents || a.label.localeCompare(b.label)),
    [data],
  );
  const files = useMemo(
    () => [...new Set(data.nodes.filter((n) => n.kind === "file" && n.file).map((n) => n.file!))].sort(),
    [data],
  );

  const [mode, setMode] = useState<"move" | "merge">(data.clones.length > 0 ? "merge" : "move");
  const [funcId, setFuncId] = useState<string>(funcs[0]?.id ?? "");
  const [destFile, setDestFile] = useState<string>("backend/shared/common.py");
  const [cloneIdx, setCloneIdx] = useState<number>(0);
  const [draggedId, setDraggedId] = useState<string | null>(null);

  useEffect(() => {
    if (funcs.length && !funcs.some((f) => f.id === funcId)) {
      setFuncId(funcs[0].id);
    }
  }, [funcs, funcId]);

  const moveRes = useMemo(() => (funcId ? runMoveSimulation(data, funcId, destFile) : null), [data, funcId, destFile]);
  const activeClone = data.clones[Math.min(cloneIdx, Math.max(0, data.clones.length - 1))];
  const mergeRes = useMemo(
    () => (activeClone ? runMergeSimulation(data, activeClone.a, activeClone.b) : null),
    [data, activeClone],
  );
  const nodeMap = useMemo(() => new Map(data.nodes.map((n) => [n.id, n])), [data]);

  return (
    <div className="whatif-wrap">
      <div className="whatif-modebar">
        <div>
          <span className="eyebrow">{tr ? "MİMARİ WHAT-IF SANDBOX" : "WHAT-IF ARCHITECTURE SANDBOX"}</span>
          <h3>
            {tr
              ? "Koda Dokunmadan Önce Taşıma ve İkiz Birleştirme Simülasyonu"
              : "Simulate Module Moves & Twin Consolidation Before Editing Code"}
          </h3>
        </div>
        <div className="seg">
          <button className={mode === "move" ? "on" : ""} onClick={() => setMode("move")}>
            {tr ? "Fonksiyon / Modül Taşı (Sürükle-Bırak)" : "Move Function (Drag & Drop)"}
          </button>
          <button className={mode === "merge" ? "on" : ""} onClick={() => setMode("merge")}>
            {tr ? `İkizleri Birleştir (${data.clones.length})` : `Consolidate Twins (${data.clones.length})`}
          </button>
        </div>
      </div>

      {mode === "move" ? (
        <div className="whatif-dnd-grid">
          {/* Drag Source Column */}
          <div className="whatif-col">
            <div className="section-title">
              {tr ? "1. Taşınacak Fonksiyonu Seçin veya Sürükleyin" : "1. Pick or Drag Function to Relocate"}
            </div>
            <div className="whatif-scroll">
              {funcs.map((f) => (
                <div
                  key={f.id}
                  draggable
                  onDragStart={() => setDraggedId(f.id)}
                  onClick={() => setFuncId(f.id)}
                  className={funcId === f.id ? "tree-row selected" : "tree-row"}
                  style={{ cursor: "grab" }}
                >
                  <i className="swatch" style={{ background: f.layer ? colors[f.layer] : "#888" }} />
                  <span className="row-name">{f.label}</span>
                  <span className="mono muted">{f.file}</span>
                </div>
              ))}
            </div>
          </div>

          {/* Drop Target Column */}
          <div className="whatif-col">
            <div className="section-title">
              {tr ? "2. Hedef Modüle Bırakın (veya Yeni Dosya Yazın)" : "2. Drop Onto Target Module (or Enter New Path)"}
            </div>
            <input
              className="whatif-path-input mono"
              value={destFile}
              onChange={(e) => setDestFile(e.target.value)}
              placeholder="backend/shared/service.py"
            />
            <div className="whatif-scroll">
              {files.map((fp) => (
                <div
                  key={fp}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={() => {
                    if (draggedId) setFuncId(draggedId);
                    setDestFile(fp);
                  }}
                  onClick={() => setDestFile(fp)}
                  className={destFile === fp ? "drop-zone active" : "drop-zone"}
                >
                  <span className="mono">{fp}</span>
                  <span className="muted small">{tr ? "Buraya bırak" : "Drop here"}</span>
                </div>
              ))}
            </div>
          </div>

          {/* Simulation Result Column */}
          <div className="whatif-col result">
            <div className="section-title">{tr ? "3. Canlı Mimari Etki Hesabı" : "3. Live Architectural Impact Delta"}</div>
            {moveRes && (
              <div className="sim-result-box">
                <div className="sr-head">
                  <span className="mono">
                    <b>{moveRes.node.label}</b>: {moveRes.fromFile} → {moveRes.toFile}
                  </span>
                  <span
                    className={
                      moveRes.verdict === "improved"
                        ? "sev-tag low"
                        : moveRes.verdict === "caution"
                          ? "sev-tag high"
                          : "sev-tag medium"
                    }
                  >
                    {moveRes.verdict === "improved"
                      ? tr
                        ? "MİMARİ İYİLEŞME"
                        : "IMPROVED COUPLING"
                      : moveRes.verdict === "caution"
                        ? tr
                          ? "EK BAĞIMLILIK RİSKİ"
                          : "INCREASED COUPLING"
                        : tr
                          ? "NÖTR TAŞIMA"
                          : "NEUTRAL MOVE"}
                  </span>
                </div>

                <div className="sr-metrics">
                  <div className="sr-metric">
                    <span className="muted small">{tr ? "Dosyalar Arası Bağ" : "Cross-File Coupling"}</span>
                    <b>
                      {moveRes.couplingBefore} → {moveRes.couplingAfter}{" "}
                      <small>({moveRes.couplingDelta >= 0 ? `+${moveRes.couplingDelta}` : moveRes.couplingDelta})</small>
                    </b>
                  </div>
                  <div className="sr-metric">
                    <span className="muted small">{tr ? "Döngüsel Bağımlılık" : "Circular Imports"}</span>
                    <b>
                      {moveRes.cyclesBefore.length} → {moveRes.cyclesAfter.length}
                    </b>
                  </div>
                  <div className="sr-metric">
                    <span className="muted small">{tr ? "Import Güncellemesi" : "Import Rewrites"}</span>
                    <b>{moveRes.rewrites.length}</b>
                  </div>
                </div>

                <div className="section-title" style={{ marginTop: 14 }}>
                  {tr ? "Gerekli Import Güncelleme Planı" : "Required Import Migration Plan"}
                </div>
                {moveRes.rewrites.length === 0 ? (
                  <div className="empty-note">
                    {tr ? "Ekstra dosya import güncellemesi gerekmiyor." : "No cross-file import rewrites required."}
                  </div>
                ) : (
                  <div className="sr-list">
                    {moveRes.rewrites.map((rw, idx) => (
                      <div key={idx} className="sr-row">
                        <span className="mono">{rw.file}</span>
                        <span className="muted small">
                          {rw.kind === "caller"
                            ? tr
                              ? `«${rw.symbol}» çağrısı için yeni modülü import et`
                              : `Update import in caller «${rw.symbol}»`
                            : tr
                              ? `Yerel yardımcı «${rw.symbol}» bağımlılığını taşı veya import et`
                              : `Import helper «${rw.symbol}» into target module`}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="whatif-merge-layout">
          {data.clones.length === 0 ? (
            <div className="empty-note">
              {tr ? "Projede birleştirilecek yapısal ikiz bulunmuyor." : "No structural twins detected to consolidate."}
            </div>
          ) : (
            <>
              <div className="whatif-col">
                <div className="section-title">{tr ? "Birleştirilecek İkiz Çiftini Seçin" : "Select Twin Pair to Consolidate"}</div>
                {data.clones.map((c, i) => {
                  const na = nodeMap.get(c.a);
                  const nb = nodeMap.get(c.b);
                  return (
                    <button
                      key={i}
                      className={i === cloneIdx ? "twin-select-card active" : "twin-select-card"}
                      onClick={() => setCloneIdx(i)}
                    >
                      <span className="sev-tag high">{Math.round(c.similarity * 100)}% {c.kind}</span>
                      <div className="tsc-names" style={{ marginTop: 6 }}>
                        <span>{na?.label}</span>
                        <span className="muted">←</span>
                        <span>{nb?.label}</span>
                      </div>
                    </button>
                  );
                })}
              </div>

              {mergeRes && (
                <div className="sim-result-box">
                  <div className="sr-head">
                    <span className="mono">
                      {tr ? "Korunacak Otorite:" : "Canonical Function:"} <b>{mergeRes.keep.label}</b> ({mergeRes.keep.file})
                    </span>
                    <button className="inline-btn" onClick={() => onOpenInMap(mergeRes.keep.id)}>
                      {tr ? "Haritada Göster →" : "Show on Map →"}
                    </button>
                  </div>

                  <div className="sr-metrics">
                    <div className="sr-metric">
                      <span className="muted small">{tr ? "Silinen Kopya AST Düğümü" : "Eliminated AST Tokens"}</span>
                      <b>-{mergeRes.savedTokens}</b>
                    </div>
                    <div className="sr-metric">
                      <span className="muted small">{tr ? "Kapatılan İkiz Riski" : "Clones Resolved"}</span>
                      <b>{mergeRes.eliminatedClones}</b>
                    </div>
                    <div className="sr-metric">
                      <span className="muted small">{tr ? "Yönlendirilecek Çağrı" : "Callers Re-routed"}</span>
                      <b>{mergeRes.reroutedCallers.length}</b>
                    </div>
                  </div>

                  <p className="muted" style={{ marginTop: 12, lineHeight: 1.5 }}>
                    {mergeRes.crossLanguage
                      ? tr
                        ? `«${mergeRes.remove.label}» (${mergeRes.remove.lang}) farklı dilde yazılmış bir kopya. İstemci tarafında tekrar hesaplamak yerine «${mergeRes.keep.label}» (${mergeRes.keep.lang}) sonucunu API yanıtından okuyun.`
                        : `«${mergeRes.remove.label}» (${mergeRes.remove.lang}) is a cross-language re-implementation. Remove client duplication and consume the authoritative result returned by «${mergeRes.keep.label}» (${mergeRes.keep.lang}).`
                      : tr
                        ? `«${mergeRes.remove.file}» içindeki «${mergeRes.remove.label}» kopyasını kaldırıp aşağıdaki çağrı noktalarını «${mergeRes.keep.label}» fonksiyonuna yönlendirin:`
                        : `Delete duplicate «${mergeRes.remove.label}» in «${mergeRes.remove.file}» and re-point the following call sites to «${mergeRes.keep.label}»:`}
                  </p>

                  {mergeRes.reroutedCallers.map((rc, idx) => (
                    <div key={idx} className="sr-row">
                      <b>{rc.caller}</b>
                      <span className="mono muted">{rc.file}</span>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}

export function DiffShieldPanel({
  locale,
  isLive,
  onOpenInMap,
}: {
  locale: Locale;
  isLive: boolean;
  onOpenInMap: (id: string) => void;
}) {
  const tr = locale === "tr";
  const [baseRef, setBaseRef] = useState("HEAD~1");
  const [diffData, setDiffData] = useState<DiffShieldData | null>(null);
  const [busy, setBusy] = useState(false);

  const loadDiff = useCallback(async (ref: string) => {
    if (!isLive) return;
    setBusy(true);
    try {
      const r = await fetch(`/api/diff?base=${encodeURIComponent(ref)}`);
      if (r.ok) setDiffData(await r.json());
    } finally {
      setBusy(false);
    }
  }, [isLive]);

  useEffect(() => {
    loadDiff("HEAD~1");
  }, [loadDiff]);

  if (!isLive) {
    return (
      <div className="pad muted">
        {tr
          ? "Git Diff Kalkanı canlı sunucu veya `jfu diff` CLI komutuyla çalışır."
          : "Git Diff Shield requires a live repository server or the `jfu diff` CLI command."}
      </div>
    );
  }

  return (
    <div className="whatif-wrap">
      <div className="whatif-modebar">
        <div>
          <span className="eyebrow">GIT DIFF & PR SHIELD</span>
          <h3>
            {tr
              ? "Son Commit Kırılma & Unutulan İkiz Denetimi"
              : "Commit / PR Blast Radius & Forgotten Twin Check"}
          </h3>
        </div>
        <div className="custom-path-row" style={{ width: 280 }}>
          <input value={baseRef} onChange={(e) => setBaseRef(e.target.value)} placeholder="HEAD~1" />
          <button className="btn-secondary" onClick={() => loadDiff(baseRef)} disabled={busy}>
            {tr ? "Analiz Et" : "Check Diff"}
          </button>
        </div>
      </div>

      {diffData && (
        <div className="sim-result-box">
          <div className="sr-metrics">
            <div className="sr-metric">
              <span className="muted small">{tr ? "Değişen Dosya" : "Changed Files"}</span>
              <b>{diffData.changed_files.length}</b>
            </div>
            <div className="sr-metric">
              <span className="muted small">{tr ? "Değişen Sembol" : "Touched Symbols"}</span>
              <b>{diffData.touched_nodes.length}</b>
            </div>
            <div className="sr-metric">
              <span className="muted small">{tr ? "Etkilenen Üst Katman" : "Downstream Affected"}</span>
              <b>{diffData.affected.length}</b>
            </div>
            <div className="sr-metric">
              <span className="muted small">{tr ? "Güncellenmeyen İkiz" : "Unupdated Twins"}</span>
              <b style={{ color: diffData.unupdated_twins.length ? "#f28b82" : "inherit" }}>
                {diffData.unupdated_twins.length}
              </b>
            </div>
          </div>

          {diffData.unupdated_twins.length > 0 && (
            <div className="twins-callout" style={{ marginTop: 14 }}>
              <div className="tc-head">
                {tr
                  ? "Kritik: Değiştirilen Fonksiyonun İkizi Bu Commit'te Güncellenmedi!"
                  : "Critical: Modified Function Has an Unupdated Structural Twin!"}
              </div>
              {diffData.unupdated_twins.map((tw, idx) => (
                <div key={idx} className="sr-row" onClick={() => onOpenInMap(tw.twin)} style={{ cursor: "pointer" }}>
                  <span>
                    <b>{tw.modified_label}</b> → {tr ? "unutulan ikiz:" : "unupdated twin:"} <b>{tw.twin_label}</b> ({tw.twin_file}:{tw.twin_line})
                  </span>
                  <span className="sev-tag high">{Math.round(tw.similarity * 100)}% {tw.kind}</span>
                </div>
              ))}
            </div>
          )}

          {diffData.affected.length > 0 && (
            <div style={{ marginTop: 14 }}>
              <div className="section-title">
                {tr ? "Bu Commit'in Etkilediği Üst Bileşenler" : "Downstream Components Impacted by Diff"}
              </div>
              <div className="sr-list">
                {diffData.affected.slice(0, 20).map((a) => (
                  <div key={a.id} className="sr-row" onClick={() => onOpenInMap(a.id)} style={{ cursor: "pointer" }}>
                    <span>
                      <span className="step-tag">+{a.depth}</span> <b>{a.label}</b>
                    </span>
                    <span className="mono muted">{a.file ? `${a.file}:${a.line}` : a.layer}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
