import { useEffect, useRef, useState } from "react";
import cytoscape, { type Core, type ElementDefinition } from "cytoscape";
import fcose from "cytoscape-fcose";
import { getKindMeta, getLayerMeta, LAYER_COLORS, t } from "./i18n";
import { IconFit } from "./Icons";
import type { AnalysisData, GNode, ImpactResult, Locale } from "./types";

cytoscape.use(fcose);

export type LayoutMode = "blueprint" | "force";

function nodeColor(n: GNode): string {
  if (n.meta?.missing) return "#e5534b";
  if (n.kind === "route") return "#2fb39f";
  return LAYER_COLORS[n.layer ?? ""] ?? "#8a919e";
}

interface Props {
  data: AnalysisData;
  locale: Locale;
  visibleKinds: Set<string>;
  visibleLayers: Set<string>;
  showClones: boolean;
  selected: string | null;
  impact: ImpactResult | null;
  onSelect: (id: string | null) => void;
  onToggleKind: (k: string) => void;
  onToggleClones: () => void;
}

export function Graph({
  data,
  locale,
  visibleKinds,
  visibleLayers,
  showClones,
  selected,
  impact,
  onSelect,
  onToggleKind,
  onToggleClones,
}: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const cyRef = useRef<Core | null>(null);
  const [layoutMode, setLayoutMode] = useState<LayoutMode>("blueprint");
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  const str = t(locale);
  const kindMeta = getKindMeta(locale);
  const layerMeta = getLayerMeta(locale);

  const fitView = () => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.fit(undefined, 36);
    if (cy.zoom() > 1.1) {
      cy.zoom({ level: 1.1, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
    }
  };

  const adjustZoom = (factor: number) => {
    const cy = cyRef.current;
    if (!cy) return;
    const next = Math.max(0.25, Math.min(2.6, cy.zoom() * factor));
    cy.zoom({ level: next, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
  };

  useEffect(() => {
    if (!ref.current) return;
    const s = t(locale);
    const km = getKindMeta(locale);

    const tierRows: { key: string; title: string; match: (n: GNode) => boolean }[] = [
      { key: "frontend", title: s.tierFrontend, match: (n) => n.layer === "frontend" },
      { key: "api", title: s.tierApi, match: (n) => n.kind === "route" },
      { key: "backend", title: s.tierBackend, match: (n) => n.layer === "backend" && n.kind !== "route" },
      { key: "database", title: s.tierDb, match: (n) => n.layer === "database" },
      { key: "config", title: s.tierConfig, match: (n) => n.layer === "config" },
    ];

    const keptNodes = data.nodes.filter(
      (n) => visibleKinds.has(n.kind) && (n.layer == null || visibleLayers.has(n.layer)),
    );
    const keep = new Set(keptNodes.map((n) => n.id));

    const positions = new Map<string, { x: number; y: number }>();
    const els: ElementDefinition[] = [];

    if (layoutMode === "blueprint") {
      const perRow = 3;
      const colGap = 206;
      const subRowGap = 46;
      const tierGap = 76;
      const assigned = new Set<string>();
      let cursorY = 0;

      for (const tier of tierRows) {
        const members = keptNodes
          .filter((n) => !assigned.has(n.id) && tier.match(n))
          .sort(
            (a, b) =>
              b.dependents - a.dependents ||
              (a.file ?? "").localeCompare(b.file ?? "") ||
              a.label.localeCompare(b.label),
          );
        if (members.length === 0) continue;
        members.forEach((m) => assigned.add(m.id));

        els.push({
          data: { id: `__hdr_${tier.key}`, label: `${tier.title} (${members.length})` },
          position: { x: 0, y: cursorY },
          selectable: false,
          grabbable: false,
          classes: "tier-header",
        });
        cursorY += 32;

        const totalSubRows = Math.ceil(members.length / perRow);
        for (let r = 0; r < totalSubRows; r++) {
          const slice = members.slice(r * perRow, (r + 1) * perRow);
          const startX = -((slice.length - 1) * colGap) / 2;
          slice.forEach((n, cIdx) => {
            positions.set(n.id, { x: startX + cIdx * colGap, y: cursorY + r * subRowGap });
          });
        }
        cursorY += (totalSubRows - 1) * subRowGap + tierGap;
      }

      const leftovers = keptNodes.filter((n) => !assigned.has(n.id));
      leftovers.forEach((n, idx) => {
        positions.set(n.id, { x: (idx % perRow) * colGap, y: cursorY + Math.floor(idx / perRow) * subRowGap });
      });
    }

    for (const n of keptNodes) {
      const short = n.kind === "file" ? (n.label.split("/").pop() ?? n.label) : n.label;
      const trimmed = short.length > 24 ? short.slice(0, 23) + "…" : short;
      const tag = km[n.kind]?.badge ?? "";
      const label = tag ? `${tag} · ${trimmed}` : trimmed;
      const width = Math.max(128, Math.min(194, label.length * 6.8 + 20));
      els.push({
        data: {
          id: n.id,
          label,
          accent: nodeColor(n),
          w: width,
        },
        position: positions.get(n.id),
        classes: [n.kind, n.meta?.missing ? "missing" : ""].filter(Boolean).join(" "),
      });
    }

    let i = 0;
    for (const e of data.edges) {
      if (e.kind === "contains" || !keep.has(e.source) || !keep.has(e.target)) continue;
      els.push({
        data: { id: `e${i++}`, source: e.source, target: e.target, kind: e.kind },
        classes: `${e.kind} conf-${e.confidence}`,
      });
    }
    if (showClones) {
      for (const c of data.clones) {
        if (!keep.has(c.a) || !keep.has(c.b)) continue;
        const pctLabel = locale === "tr" ? `%${Math.round(c.similarity * 100)} ikiz` : `${Math.round(c.similarity * 100)}% twin`;
        els.push({
          data: { id: `c${i++}`, source: c.a, target: c.b, label: pctLabel },
          classes: `clone ${c.kind}`,
        });
      }
    }

    const cy = cytoscape({
      container: ref.current,
      elements: els,
      wheelSensitivity: 0.22,
      minZoom: 0.25,
      maxZoom: 2.6,
      style: [
        {
          selector: "node",
          style: {
            shape: "round-rectangle",
            width: "data(w)",
            height: 30,
            "background-color": "#14161b",
            "border-width": 1.3,
            "border-color": "data(accent)",
            label: "data(label)",
            color: "#eceef2",
            "font-family": '"JetBrains Mono", "Cascadia Code", Consolas, monospace',
            "font-size": 11,
            "text-valign": "center",
            "text-halign": "center",
            "overlay-opacity": 0,
          } as never,
        },
        {
          selector: "node.tier-header",
          style: {
            width: 260,
            height: 20,
            "background-opacity": 0,
            "border-width": 0,
            color: "#6d7586",
            "font-family": 'Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
            "font-size": 10,
            "font-weight": 600,
            "letter-spacing": "0.09em",
          } as never,
        },
        {
          selector: "node.route",
          style: { "background-color": "#111c1b", "border-width": 1.6 },
        },
        {
          selector: "node.missing",
          style: { "background-color": "#221315", "border-style": "dashed", "border-width": 1.8, color: "#fca5a5" },
        },
        {
          selector: "node.file",
          style: { "background-color": "#101216", "border-style": "dotted", color: "#9ba1ae" },
        },
        {
          selector: "edge",
          style: {
            width: 1.25,
            "line-color": "#2c323e",
            "target-arrow-color": "#3d4556",
            "target-arrow-shape": "vee",
            "arrow-scale": 0.75,
            "curve-style": "bezier",
            opacity: 0.85,
          },
        },
        {
          selector: "edge.requests",
          style: { "line-color": "#2fb39f", "target-arrow-color": "#2fb39f", width: 1.8 },
        },
        {
          selector: "edge.field_use",
          style: { "line-color": "#5299e5", "target-arrow-color": "#5299e5", "line-style": "dotted", width: 1.4 },
        },
        {
          selector: "edge.reads_env",
          style: { "line-color": "#9a7b38", "target-arrow-color": "#9a7b38" },
        },
        {
          selector: "edge.conf-low",
          style: { "line-style": "dashed", "line-color": "#9f3a38", "target-arrow-color": "#9f3a38" },
        },
        {
          selector: "edge.clone",
          style: {
            "line-color": "#e5534b",
            "line-style": "dashed",
            width: 1.9,
            "target-arrow-shape": "none",
            "curve-style": "unbundled-bezier",
            "control-point-distances": [42],
            label: "data(label)",
            "font-size": 10,
            color: "#f28b82",
            "text-background-color": "#09090b",
            "text-background-opacity": 0.92,
            "text-background-padding": "3px",
          } as never,
        },
        { selector: ".faded", style: { opacity: 0.16 } },
        { selector: "node.tier-header.faded", style: { opacity: 0.45 } },
        {
          selector: "node.target",
          style: { "background-color": "#202532", "border-width": 2.4, "border-color": "#f4f5f8", color: "#ffffff" },
        },
        {
          selector: "node.hit",
          style: { "background-color": "#241b14", "border-width": 2, "border-color": "#e5954b", color: "#fde8d7" },
        },
        {
          selector: "node.twin",
          style: { "background-color": "#261416", "border-width": 2.2, "border-color": "#e5534b", color: "#fecdd3" },
        },
        {
          selector: "edge.hit",
          style: { "line-color": "#e5954b", "target-arrow-color": "#e5954b", width: 2.2, opacity: 1 },
        },
      ],
      layout:
        layoutMode === "blueprint"
          ? { name: "preset", fit: true, padding: 54 }
          : ({
              name: "fcose",
              animate: false,
              randomize: true,
              nodeRepulsion: () => 14000,
              idealEdgeLength: () => 130,
              nodeSeparation: 110,
              packComponents: true,
            } as never),
    });

    if (cy.zoom() > 1.08) {
      cy.zoom({ level: 1.08, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
    }

    cy.on("tap", "node", (evt) => {
      if (evt.target.hasClass("tier-header")) return;
      onSelectRef.current(evt.target.id());
    });
    cy.on("tap", (evt) => {
      if (evt.target === cy) onSelectRef.current(null);
    });

    cyRef.current = cy;
    return () => cy.destroy();
  }, [data, locale, visibleKinds, visibleLayers, showClones, layoutMode]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.batch(() => {
      cy.elements().removeClass("faded target hit twin");
      if (!selected || !impact) return;
      const hit = new Set([...impact.seeds, ...impact.affected.map((a) => a.id)]);
      const twins = new Set(impact.twins.map((t) => t.twin));
      cy.elements().addClass("faded");
      cy.nodes().forEach((n) => {
        if (n.hasClass("tier-header")) return;
        const id = n.id();
        if (id === selected) n.removeClass("faded").addClass("target");
        else if (twins.has(id)) n.removeClass("faded").addClass("twin");
        else if (hit.has(id)) n.removeClass("faded").addClass("hit");
      });
      cy.edges().forEach((e) => {
        const s = e.source().id();
        const tg = e.target().id();
        if (e.hasClass("clone")) {
          if ((hit.has(s) && twins.has(tg)) || (hit.has(tg) && twins.has(s))) e.removeClass("faded");
        } else if (hit.has(s) && hit.has(tg)) {
          e.removeClass("faded").addClass("hit");
        }
      });
    });

    if (selected && impact) {
      const activeIds = new Set([
        ...impact.seeds,
        ...impact.affected.map((a) => a.id),
        ...impact.twins.map((tw) => tw.twin),
      ]);
      const sub = cy.nodes().filter((n) => activeIds.has(n.id()));
      if (sub.length > 0) {
        cy.animate({ fit: { eles: sub, padding: 64 }, duration: 240 });
      }
    }
  }, [selected, impact]);

  const filterOrder = ["func", "route", "table", "column", "env", "file"] as const;

  return (
    <div className="canvas-wrap">
      <div className="canvas-topbar">
        <div className="filter-bar">
          {filterOrder.map((k) => (
            <button
              key={k}
              className={visibleKinds.has(k) ? "pill active" : "pill"}
              onClick={() => onToggleKind(k)}
            >
              <span className="pill-code">{kindMeta[k].badge}</span>
              {kindMeta[k].label}
            </button>
          ))}
          <button className={showClones ? "pill active danger-pill" : "pill"} onClick={onToggleClones}>
            {str.subTwins} ({data.clones.length})
          </button>
        </div>
      </div>

      <div ref={ref} className="graph-surface" />

      <div className="canvas-bottombar">
        <div className="canvas-legend">
          {Object.entries(layerMeta).map(([key, m]) => (
            <span key={key} className="leg-item">
              <i className="leg-swatch" style={{ background: m.color }} />
              {m.short}
            </span>
          ))}
          <span className="leg-sep" />
          <span className="leg-item">
            <i className="leg-line http" /> {str.httpEdge}
          </span>
          <span className="leg-item">
            <i className="leg-line twin" /> {str.twinEdge}
          </span>
        </div>

        <div className="canvas-controls">
          <div className="seg">
            <button className={layoutMode === "blueprint" ? "on" : ""} onClick={() => setLayoutMode("blueprint")}>
              {str.layoutBlueprint}
            </button>
            <button className={layoutMode === "force" ? "on" : ""} onClick={() => setLayoutMode("force")}>
              {str.layoutForce}
            </button>
          </div>
          <div className="zoom-group">
            <button onClick={() => adjustZoom(0.8)} title={str.zoomOut}>−</button>
            <button onClick={fitView} title={str.fitAll}><IconFit /></button>
            <button onClick={() => adjustZoom(1.25)} title={str.zoomIn}>+</button>
          </div>
        </div>
      </div>
    </div>
  );
}
