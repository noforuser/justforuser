export type Layer = "frontend" | "backend" | "database" | "config";
export type Locale = "tr" | "en";
export type LangPref = "auto" | "tr" | "en";

export interface GNode {
  id: string;
  kind: "file" | "func" | "route" | "http_call" | "env" | "table" | "column";
  label: string;
  file: string | null;
  line: number | null;
  end_line: number | null;
  lang: string | null;
  layer: Layer | null;
  meta: Record<string, unknown>;
  dependents: number;
}

export interface GEdge {
  source: string;
  target: string;
  kind: string;
  confidence: "high" | "medium" | "low";
}

export interface GClone {
  a: string;
  b: string;
  kind: "exact" | "near" | "cross-language";
  similarity: number;
}

export interface GWarning {
  kind: string;
  severity: "high" | "medium" | "low";
  message: string;
  node: string | null;
}

export interface Snippet {
  file: string;
  start: number;
  end: number;
  code: string;
}

export interface Preset {
  label: string;
  path: string;
}

export interface AnalysisData {
  empty?: boolean;
  root: string;
  nodes: GNode[];
  edges: GEdge[];
  clones: GClone[];
  warnings: GWarning[];
  stats: {
    nodes: Record<string, number>;
    edges: number;
    clones: Record<string, number>;
    warnings: Record<string, number>;
  };
  hotspots: { id: string; label: string; kind: string; layer: Layer | null; dependents: number }[];
  snippets?: Record<string, Snippet>;
  presets?: Preset[];
}

export interface Affected {
  id: string;
  depth: number;
  via: string;
  from: string;
  confidence: "high" | "medium" | "low";
}

export interface Twin {
  of: string;
  twin: string;
  kind: GClone["kind"];
  similarity: number;
}

export interface ImpactResult {
  target: string;
  seeds: string[];
  affected: Affected[];
  twins: Twin[];
  byLayer: Record<string, number>;
  risk: "low" | "medium" | "high";
}

export interface UserProfile {
  id: number;
  email: string;
  username: string;
  role: "admin" | "user" | "demo";
  oauth_provider: string | null;
  preferred_lang: LangPref;
  created_at: string;
}

export interface AuthStatus {
  auth_required: boolean;
  has_users: boolean;
  user: UserProfile | null;
  client_type: string | null;
  oauth: { github: boolean; google: boolean };
  public_demo?: boolean;
  demo_login_enabled?: boolean;
  desktop_mode?: boolean;
}

export interface ThirdPartyNotice {
  name: string;
  license: string;
  role: string;
}

export interface AboutInfo {
  name: string;
  version: string;
  edition: string;
  copyright: string;
  license: string;
  license_text: string;
  third_party_notices: ThirdPartyNotice[];
  third_party_full_text?: string;
}

export interface PatToken {
  id: number;
  label: string;
  token_prefix: string;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface AuditEntry {
  id: number;
  timestamp: string;
  actor: string;
  event_type: string;
  client_type: string;
  ip_address: string | null;
  meta: Record<string, unknown>;
  prev_hash: string;
  entry_hash: string;
}

export interface AuditResponse {
  integrity: {
    valid: boolean;
    checked_entries: number;
    head_hash?: string;
    broken_at_id?: number;
    reason?: string;
  };
  entries: AuditEntry[];
}

declare global {
  interface Window {
    __JFU_DATA__?: AnalysisData;
    __JFU_VSCODE_LOCALE__?: string;
  }
}
