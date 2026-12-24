import { useRef, useState } from "react";
import { t } from "./i18n";
import { BrandMark, IconFolder, IconGlobe, IconImport } from "./Icons";
import type { Locale, Preset } from "./types";

interface ImportControlsProps {
  locale: Locale;
  isDesktop: boolean;
  publicDemo: boolean;
  loading: boolean;
  error: string | null;
  presets?: Preset[];
  onBrowseFolder: () => Promise<void>;
  onImportZip: (file: File) => Promise<void>;
  onImportPath: (path: string) => Promise<void>;
  onImportGithub: (url: string) => Promise<void>;
}

function ImportControls({
  locale,
  isDesktop,
  publicDemo,
  loading,
  error,
  presets,
  onBrowseFolder,
  onImportZip,
  onImportPath,
  onImportGithub,
}: ImportControlsProps) {
  const s = t(locale);
  const [folderPath, setFolderPath] = useState("");
  const [githubUrl, setGithubUrl] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  return (
    <div className="import-controls">
      {!publicDemo && (
        <div className="import-cards">
          {isDesktop && (
            <button
              type="button"
              className="import-card primary"
              onClick={onBrowseFolder}
              disabled={loading}
            >
              <span className="import-card-icon">
                <IconFolder width={20} height={20} />
              </span>
              <div className="import-card-text">
                <b>{s.importFolderCardTitle}</b>
                <span>{s.importFolderCardSub}</span>
              </div>
            </button>
          )}

          <button
            type="button"
            className={isDesktop ? "import-card" : "import-card primary"}
            onClick={() => fileRef.current?.click()}
            disabled={loading}
          >
            <span className="import-card-icon">
              <IconImport width={20} height={20} />
            </span>
            <div className="import-card-text">
              <b>{s.importZipCardTitle}</b>
              <span>{s.importZipCardSub}</span>
            </div>
          </button>
          <input
            ref={fileRef}
            type="file"
            accept=".zip,application/zip"
            style={{ display: "none" }}
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f) void onImportZip(f);
            }}
          />
        </div>
      )}

      {!publicDemo ? (
        <div className="import-field-group">
          <label className="pop-title">{s.importPathLabel}</label>
          <div className="custom-path-row">
            <input
              placeholder={s.folderPlaceholder}
              value={folderPath}
              onChange={(e) => setFolderPath(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && folderPath.trim() && void onImportPath(folderPath)}
            />
            <button
              type="button"
              className="btn-primary"
              disabled={loading || !folderPath.trim()}
              onClick={() => void onImportPath(folderPath)}
            >
              {loading ? "…" : s.importBtn}
            </button>
          </div>
        </div>
      ) : (
        <div className="muted small">{s.demoSandboxNote}</div>
      )}

      <div className="import-field-group">
        <label className="pop-title">
          <IconGlobe width={12} height={12} style={{ verticalAlign: "-1px", marginRight: 5 }} />
          {s.importGithubLabel}
        </label>
        <div className="custom-path-row">
          <input
            placeholder="https://github.com/owner/repo"
            value={githubUrl}
            onChange={(e) => setGithubUrl(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && githubUrl.trim() && void onImportGithub(githubUrl)}
          />
          <button
            type="button"
            className="btn-primary"
            disabled={loading || !githubUrl.trim()}
            onClick={() => void onImportGithub(githubUrl)}
          >
            {loading ? "…" : s.importBtn}
          </button>
        </div>
      </div>

      {presets && presets.length > 0 && (
        <div className="import-field-group">
          <div className="pop-title">{s.switchFolderTitle}</div>
          <div className="preset-list">
            {presets.map((p) => (
              <button key={p.path} type="button" className="preset-btn" onClick={() => void onImportPath(p.path)}>
                <span>{p.label}</span>
                <span className="mono muted">{p.path}</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {error && <div className="pop-err">{error}</div>}
    </div>
  );
}

export function EmptyWorkspaceHub(props: ImportControlsProps) {
  const s = t(props.locale);
  return (
    <div className="empty-hub-wrap">
      <div className="empty-hub-card">
        <div className="empty-hub-head">
          <span className="empty-hub-logo">
            <BrandMark width={28} height={28} />
          </span>
          <div>
            <span className="eyebrow">{s.emptyEyebrow}</span>
            <h2>{s.emptyTitle}</h2>
            <p className="muted">{s.emptySubtitle}</p>
          </div>
        </div>
        <ImportControls {...props} />
      </div>
    </div>
  );
}

export function ImportModal(
  props: ImportControlsProps & {
    onClose: () => void;
  },
) {
  const s = t(props.locale);
  return (
    <div
      className="modal-backdrop"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) props.onClose();
      }}
    >
      <div className="import-modal" role="dialog" aria-modal="true" aria-label={s.importModalTitle}>
        <div className="import-modal-head">
          <div style={{ display: "flex", alignItems: "center", gap: 9 }}>
            <IconImport width={16} height={16} />
            <h3>{s.importModalTitle}</h3>
          </div>
          <button type="button" className="btn-ghost" onClick={props.onClose}>
            {s.aboutClose}
          </button>
        </div>
        <ImportControls {...props} />
      </div>
    </div>
  );
}
