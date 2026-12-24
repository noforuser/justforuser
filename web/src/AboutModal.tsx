import { useEffect, useRef, useState } from "react";
import { t } from "./i18n";
import { BrandMark } from "./Icons";
import type { AboutInfo, Locale } from "./types";

const APP_VERSION = "0.4.0";
const COPYRIGHT = "Copyright (c) 2026 noforuser (justforuser contributors)";

// Used by static HTML reports and when /api/about is unreachable. Mirrors the repo LICENSE.
const FALLBACK_LICENSE = `MIT License

Copyright (c) 2026 noforuser (justforuser contributors)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
`;

export function AboutModal({
  locale,
  isLive,
  isDesktop,
  onClose,
}: {
  locale: Locale;
  isLive: boolean;
  isDesktop: boolean;
  onClose: () => void;
}) {
  const s = t(locale);
  const [tab, setTab] = useState<"license" | "notices">("license");
  const [info, setInfo] = useState<AboutInfo | null>(null);
  const [loading, setLoading] = useState(isLive);
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  useEffect(() => {
    if (!isLive) return;
    let cancelled = false;
    fetch("/api/about")
      .then((r) => (r.ok ? (r.json() as Promise<AboutInfo>) : null))
      .catch(() => null)
      .then((body) => {
        if (cancelled) return;
        setInfo(body);
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [isLive]);

  const notices = info?.third_party_notices ?? [];

  return (
    <div
      className="modal-backdrop"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="about-modal" role="dialog" aria-modal="true" aria-label={s.aboutTitle}>
        <div className="about-head">
          <span className="about-icon">
            <BrandMark width={28} height={28} />
          </span>
          <div className="about-ident">
            <h2>
              justforuser <span className="mono muted">v{info?.version ?? APP_VERSION}</span>
            </h2>
            <span className="sev-tag low">{isDesktop ? s.aboutDesktopEdition : s.aboutWebEdition}</span>
            <p className="muted small">
              {info?.copyright ?? COPYRIGHT} · {info?.license ?? "MIT"} License
            </p>
          </div>
          <button ref={closeRef} className="btn-ghost" onClick={onClose}>
            {s.aboutClose}
          </button>
        </div>

        <div className="subtabs compact">
          <button className={tab === "license" ? "on" : ""} onClick={() => setTab("license")}>
            {s.aboutTabLicense}
          </button>
          <button className={tab === "notices" ? "on" : ""} onClick={() => setTab("notices")}>
            {s.aboutTabNotices}
          </button>
        </div>

        <div className="about-body">
          {loading ? (
            <div className="empty-note">{s.aboutLoading}</div>
          ) : tab === "license" ? (
            <pre className="about-license">{info?.license_text || FALLBACK_LICENSE}</pre>
          ) : notices.length === 0 ? (
            <div className="empty-note">{s.aboutNoticesOffline}</div>
          ) : (
            <>
              <table className="about-table">
                <thead>
                  <tr>
                    <th>{s.aboutColName}</th>
                    <th>{s.aboutColLicense}</th>
                    <th>{s.aboutColRole}</th>
                  </tr>
                </thead>
                <tbody>
                  {notices.map((n) => (
                    <tr key={n.name}>
                      <td className="mono">{n.name}</td>
                      <td>{n.license}</td>
                      <td className="muted">{n.role}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {info?.third_party_full_text && (
                <pre className="about-license" style={{ marginTop: 14 }}>
                  {info.third_party_full_text}
                </pre>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export function WelcomeBanner({
  locale,
  onView,
  onAccept,
}: {
  locale: Locale;
  onView: () => void;
  onAccept: () => void;
}) {
  const s = t(locale);
  return (
    <div className="welcome-banner" role="region" aria-label={s.welcomeTitle}>
      <div>
        <b>{s.welcomeTitle}</b>
        <p className="muted small">{s.welcomeBody}</p>
      </div>
      <button className="btn-ghost" onClick={onView}>
        {s.welcomeView}
      </button>
      <button className="btn-primary" onClick={onAccept}>
        {s.welcomeAccept}
      </button>
    </div>
  );
}
