// Client-side What-If Architecture Refactoring & Twin Consolidation engine (1:1 parity with engine/whatif.py).
import type { AnalysisData, GNode } from "./types";

export interface MoveSimulation {
  node: GNode;
  fromFile: string;
  toFile: string;
  couplingBefore: number;
  couplingAfter: number;
  couplingDelta: number;
  cyclesBefore: string[][];
  cyclesAfter: string[][];
  cyclesDelta: number;
  rewrites: { file: string; symbol: string; kind: "caller" | "callee" }[];
  verdict: "improved" | "neutral" | "caution";
}

export interface MergeSimulation {
  keep: GNode;
  remove: GNode;
  crossLanguage: boolean;
  savedTokens: number;
  eliminatedClones: number;
  reroutedCallers: { caller: string; file: string }[];
  verdict: "improved" | "neutral";
}

function buildFileEdges(
  data: AnalysisData,
  nodeMap: Map<string, GNode>,
  movedId?: string,
  destFile?: string,
): Set<string> {
  const edges = new Set<string>();
  const symbolFilePairs = new Set<string>();
  const fileOf = (id: string): string | null => {
    if (movedId && id === movedId) return destFile ?? null;
    return nodeMap.get(id)?.file ?? null;
  };
  const origFile = movedId ? (nodeMap.get(movedId)?.file ?? null) : null;

  for (const e of data.edges) {
    if (e.kind === "contains" || e.kind === "defines" || e.kind === "belongs_to" || e.kind === "imports") continue;
    const sf = fileOf(e.source);
    const tf = fileOf(e.target);
    if (sf && tf && sf !== tf) {
      const key = `${sf}>>>${tf}`;
      edges.add(key);
      symbolFilePairs.add(key);
    }
  }

  const movedCalleesFiles = new Set<string>();
  const movedCallersFiles = new Set<string>();
  if (movedId) {
    for (const e of data.edges) {
      if (e.kind === "contains" || e.kind === "defines" || e.kind === "belongs_to" || e.kind === "imports") continue;
      if (e.source === movedId) {
        const tf = nodeMap.get(e.target)?.file;
        if (tf && tf !== origFile) movedCalleesFiles.add(tf);
      } else if (e.target === movedId) {
        const sf = nodeMap.get(e.source)?.file;
        if (sf && sf !== origFile) movedCallersFiles.add(sf);
      }
    }
  }

  for (const e of data.edges) {
    if (e.kind !== "imports") continue;
    const sf = nodeMap.get(e.source)?.file;
    const tf = nodeMap.get(e.target)?.file;
    if (!sf || !tf || sf === tf) continue;
    if (movedId && origFile) {
      if (sf === origFile && movedCalleesFiles.has(tf) && !symbolFilePairs.has(`${origFile}>>>${tf}`)) continue;
      if (tf === origFile && movedCallersFiles.has(sf) && !symbolFilePairs.has(`${sf}>>>${origFile}`)) continue;
    }
    edges.add(`${sf}>>>${tf}`);
  }

  if (movedId && origFile && destFile && origFile !== destFile) {
    for (const e of data.edges) {
      if (e.source === movedId && (e.kind === "calls" || e.kind === "uses")) {
        const tf = nodeMap.get(e.target)?.file;
        if (tf === origFile) edges.add(`${destFile}>>>${origFile}`);
      }
    }
  }

  return edges;
}

function findCycles(edgeSet: Set<string>): string[][] {
  const adj = new Map<string, string[]>();
  const verts = new Set<string>();
  for (const raw of edgeSet) {
    const [u, v] = raw.split(">>>");
    verts.add(u);
    verts.add(v);
    if (!adj.has(u)) adj.set(u, []);
    adj.get(u)!.push(v);
  }

  const index = new Map<string, number>();
  const low = new Map<string, number>();
  const onStack = new Set<string>();
  const stack: string[] = [];
  const sccs: string[][] = [];
  let counter = 0;

  const strong = (v: string) => {
    index.set(v, counter);
    low.set(v, counter);
    counter++;
    stack.push(v);
    onStack.add(v);

    for (const w of adj.get(v) ?? []) {
      if (!index.has(w)) {
        strong(w);
        low.set(v, Math.min(low.get(v)!, low.get(w)!));
      } else if (onStack.has(w)) {
        low.set(v, Math.min(low.get(v)!, index.get(w)!));
      }
    }

    if (low.get(v) === index.get(v)) {
      const comp: string[] = [];
      while (true) {
        const w = stack.pop()!;
        onStack.delete(w);
        comp.push(w);
        if (w === v) break;
      }
      if (comp.length > 1) sccs.push(comp.sort());
    }
  };

  for (const v of [...verts].sort()) {
    if (!index.has(v)) strong(v);
  }
  return sccs;
}

export function computeVerdict(cyclesDelta: number, couplingDelta: number): "improved" | "neutral" | "caution" {
  if (cyclesDelta < 0 || (cyclesDelta === 0 && couplingDelta < 0)) return "improved";
  if (cyclesDelta > 0 || couplingDelta > 0) return "caution";
  return "neutral";
}

export function runMoveSimulation(data: AnalysisData, nodeId: string, targetFile: string): MoveSimulation | null {
  const nodeMap = new Map(data.nodes.map((n) => [n.id, n]));
  const node = nodeMap.get(nodeId);
  const dest = targetFile.trim().replace(/\\/g, "/").replace(/^\/+/, "");
  if (!node || !dest) return null;

  const orig = node.file ?? "";
  const before = buildFileEdges(data, nodeMap);
  const after = buildFileEdges(data, nodeMap, nodeId, dest);

  const cyclesBefore = findCycles(before);
  const cyclesAfter = findCycles(after);

  const rewrites: MoveSimulation["rewrites"] = [];
  for (const e of data.edges) {
    if (e.target === nodeId && (e.kind === "calls" || e.kind === "uses")) {
      const caller = nodeMap.get(e.source);
      if (caller?.file && caller.file !== dest) {
        rewrites.push({ file: caller.file, symbol: caller.label, kind: "caller" });
      }
    } else if (e.source === nodeId && (e.kind === "calls" || e.kind === "uses")) {
      const callee = nodeMap.get(e.target);
      if (callee?.file && callee.file === orig && orig !== dest) {
        rewrites.push({ file: dest, symbol: callee.label, kind: "callee" });
      }
    }
  }

  const couplingDelta = after.size - before.size;
  const cyclesDelta = cyclesAfter.length - cyclesBefore.length;

  return {
    node,
    fromFile: orig,
    toFile: dest,
    couplingBefore: before.size,
    couplingAfter: after.size,
    couplingDelta,
    cyclesBefore,
    cyclesAfter,
    cyclesDelta,
    rewrites,
    verdict: computeVerdict(cyclesDelta, couplingDelta),
  };
}

export function runMergeSimulation(data: AnalysisData, keepId: string, removeId: string): MergeSimulation | null {
  const nodeMap = new Map(data.nodes.map((n) => [n.id, n]));
  const keep = nodeMap.get(keepId);
  const remove = nodeMap.get(removeId);
  if (!keep || !remove) return null;

  const reroutedCallers: { caller: string; file: string }[] = [];
  for (const e of data.edges) {
    if (e.target === removeId && (e.kind === "calls" || e.kind === "uses")) {
      const c = nodeMap.get(e.source);
      if (c) reroutedCallers.push({ caller: c.label, file: c.file ?? "" });
    }
  }

  const savedTokens = Number(remove.meta?.tokens ?? 0);
  const eliminatedClones = data.clones.filter((c) => c.a === removeId || c.b === removeId).length;
  return {
    keep,
    remove,
    crossLanguage: keep.lang !== remove.lang,
    savedTokens,
    eliminatedClones,
    reroutedCallers,
    verdict: savedTokens > 0 || eliminatedClones > 0 ? "improved" : "neutral",
  };
}
