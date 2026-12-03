// Client-side mirror of engine.analyzer.Analysis.impact so the static HTML report works offline.
import type { Affected, AnalysisData, ImpactResult, Twin } from "./types";

const NON_PROPAGATING = new Set(["contains"]);
const CONF_RANK = { high: 0, medium: 1, low: 2 } as const;

export function buildIndex(data: AnalysisData) {
  const reverse = new Map<string, { source: string; kind: string; confidence: Affected["confidence"] }[]>();
  const contains = new Map<string, string[]>();
  for (const e of data.edges) {
    if (e.kind === "contains") {
      if (!contains.has(e.source)) contains.set(e.source, []);
      contains.get(e.source)!.push(e.target);
    }
    if (NON_PROPAGATING.has(e.kind)) continue;
    if (!reverse.has(e.target)) reverse.set(e.target, []);
    reverse.get(e.target)!.push({ source: e.source, kind: e.kind, confidence: e.confidence });
  }
  const nodes = new Map(data.nodes.map((n) => [n.id, n]));
  return { reverse, contains, nodes };
}

export type GraphIndex = ReturnType<typeof buildIndex>;

export function computeImpact(data: AnalysisData, idx: GraphIndex, target: string): ImpactResult {
  const node = idx.nodes.get(target);
  const seeds = [target, ...(node?.kind === "file" ? idx.contains.get(target) ?? [] : [])];
  const seen = new Map<string, Affected>();
  const seedSet = new Set(seeds);
  const queue: { id: string; depth: number; conf: Affected["confidence"] }[] = seeds.map((s) => ({ id: s, depth: 0, conf: "high" }));
  while (queue.length) {
    const cur = queue.shift()!;
    for (const e of idx.reverse.get(cur.id) ?? []) {
      if (seedSet.has(e.source) || seen.has(e.source)) continue;
      const conf = CONF_RANK[e.confidence] > CONF_RANK[cur.conf] ? e.confidence : cur.conf;
      seen.set(e.source, { id: e.source, depth: cur.depth + 1, via: e.kind, from: cur.id, confidence: conf });
      queue.push({ id: e.source, depth: cur.depth + 1, conf });
    }
  }
  const affected = [...seen.values()].sort((a, b) => a.depth - b.depth);

  const twins: Twin[] = [];
  for (const c of data.clones) {
    if (seedSet.has(c.a) && !seedSet.has(c.b)) twins.push({ of: c.a, twin: c.b, kind: c.kind, similarity: c.similarity });
    else if (seedSet.has(c.b) && !seedSet.has(c.a)) twins.push({ of: c.b, twin: c.a, kind: c.kind, similarity: c.similarity });
  }
  twins.sort((a, b) => b.similarity - a.similarity);

  const byLayer: Record<string, number> = {};
  for (const a of affected) {
    const l = idx.nodes.get(a.id)?.layer ?? "other";
    byLayer[l] = (byLayer[l] ?? 0) + 1;
  }
  const layers = Object.keys(byLayer).length;
  const score = affected.length + 4 * twins.length + 3 * Math.max(0, layers - 1);
  const risk = score >= 15 ? "high" : score >= 5 ? "medium" : "low";
  return { target, seeds, affected, twins, byLayer, risk };
}
