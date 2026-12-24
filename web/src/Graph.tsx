import { useEffect, useRef, useState } from "react";
import cytoscape, { type Core, type ElementDefinition } from "cytoscape";
import fcose from "cytoscape-fcose";
import {
  DEFAULT_CATEGORY_COLORS,
  getKindMeta,
  getLayerMeta,
  mixHex,
  t,
  type CategoryColorKey,
  type CategoryColors,
} from "./i18n";
import { IconFit } from "./Icons";
import type { AnalysisData, GNode, ImpactResult, Locale } from "./types";

cytoscape.use(fcose);

export type LayoutMode = "blueprint" | "force";

function nodeColor(n: GNode, colors: CategoryColors): string {
  if (n.meta?.missing) return "#e5534b";
  if (n.kind === "route") return colors.route;
  return n.layer ? colors[n.layer] : "#8a919e";
}

function graphStyle(colors: CategoryColors) {
  // Secondary shades keep their hand-tuned values for default colors and are
  // derived from the chosen color only once the user customizes it.
  const shade = (key: CategoryColorKey, original: string, derive: (c: string) => string) =>
    colors[key] === DEFAULT_CATEGORY_COLORS[key] ? original : derive(colors[key]);
  const routeFill = shade("route", "#111c1b", (c) => mixHex(c, "#111317", 0.08));
  const envEdge = shade("config", "#9a7b38", (c) => mixHex(c, "#09090b", 0.72));
  const twinLabel = shade("twin", "#f28b82", (c) => mixHex(c, "#ffffff", 0.75));
  const twinFill = shade("twin", "#261416", (c) => mixHex(c, "#14161b", 0.14));
  const twinNodeText = shade("twin", "#fecdd3", (c) => mixHex(c, "#ffffff", 0.3));

  return [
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
      },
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
      },
    },
    { selector: "node.route", style: { "background-color": routeFill, "border-width": 1.6 } },
    {
      selector: "node.missing",
      style: { "background-color": "#221315", "border-style": "dashed", "border-width": 1.8, color: "#fca5a5" },
    },
    { selector: "node.file", style: { "background-color": "#101216", "border-style": "dotted", color: "#9ba1ae" } },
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
    { selector: "edge.requests", style: { "line-color": colors.route, "target-arrow-color": colors.route, width: 1.8 } },
    {
      selector: "edge.field_use",
      style: {
        "line-color": colors.frontend,
        "target-arrow-color": colors.frontend,
        "line-style": "dotted",
        width: 1.4,
      },
    },
    { selector: "edge.reads_env", style: { "line-color": envEdge, "target-arrow-color": envEdge } },
    {
      selector: "edge.conf-low",
      style: { "line-style": "dashed", "line-color": "#9f3a38", "target-arrow-color": "#9f3a38" },
    },
    {
      selector: "edge.clone",
      style: {
        "line-color": colors.twin,
        "line-style": "dashed",
        width: 1.9,
        "target-arrow-shape": "none",
        "curve-style": "unbundled-bezier",
        "control-point-distances": [42],
        label: "data(label)",
        "font-size": 10,
        color: twinLabel,
        "text-background-color": "#09090b",
        "text-background-opacity": 0.92,
        "text-background-padding": "3px",
      },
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
      style: { "background-color": twinFill, "border-width": 2.2, "border-color": colors.twin, color: twinNodeText },
    },
    {
      selector: "edge.hit",
      style: { "line-color": "#e5954b", "target-arrow-color": "#e5954b", width: 2.2, opacity: 1 },
    },
  ] as never;
}

interface Props {
  data: AnalysisData;
  locale: Locale;
  visibleKinds: Set<string>;
  visibleLayers: Set<string>;
  showClones: boolean;
  colors: CategoryColors;
  onCustomizeColor: (key: CategoryColorKey) => void;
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
  colors,
  onCustomizeColor,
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
  // Read by the build effect so a color change restyles in place instead of rebuilding.
  const colorsRef = useRef(colors);
  colorsRef.current = colors;

  const str = t(locale);
  const kindMeta = getKindMeta(locale);
  const layerMeta = getLayerMeta(locale, colors);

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
          accent: nodeColor(n, colorsRef.current),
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
      style: graphStyle(colorsRef.current),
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
    return () => {
      cyRef.current = null;
      cy.destroy();
    };
  }, [data, locale, visibleKinds, visibleLayers, showClones, layoutMode]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    const byId = new Map(data.nodes.map((n) => [n.id, n]));
    cy.batch(() => {
      cy.nodes().forEach((el) => {
        const n = byId.get(el.id());
        if (n) el.data("accent", nodeColor(n, colors));
      });
    });
    (cy.style() as unknown as { fromJson: (json: unknown) => { update: () => void } })
      .fromJson(graphStyle(colors))
      .update();
  }, [colors, data]);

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
  const customizeLabel = (name: string) => `${str.colorsCustomize}: ${name}`;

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
          {(Object.keys(layerMeta) as (keyof typeof layerMeta)[]).map((key) => (
            <button
              key={key}
              type="button"
              data-color-trigger="1"
              className="leg-item leg-btn"
              onClick={() => onCustomizeColor(key)}
              title={customizeLabel(layerMeta[key].short)}
            >
              <i className="leg-swatch" style={{ background: layerMeta[key].color }} />
              {layerMeta[key].short}
            </button>
          ))}
          <span className="leg-sep" />
          <button
            type="button"
            data-color-trigger="1"
            className="leg-item leg-btn"
            onClick={() => onCustomizeColor("route")}
            title={customizeLabel(str.catRoute)}
          >
            <i className="leg-line http" style={{ borderTopColor: colors.route }} /> {str.httpEdge}
          </button>
          <button
            type="button"
            data-color-trigger="1"
            className="leg-item leg-btn"
            onClick={() => onCustomizeColor("twin")}
            title={customizeLabel(str.catTwin)}
          >
            <i className="leg-line twin" style={{ borderTopColor: colors.twin }} /> {str.twinEdge}
          </button>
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
