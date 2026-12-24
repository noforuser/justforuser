import { useCallback, useEffect, useState, type FormEvent } from "react";
import { t } from "./i18n";
import { BrandMark, IconGlobe, IconLock, IconRefresh } from "./Icons";
import type { AuditResponse, AuthStatus, LangPref, Locale, PatToken, UserProfile } from "./types";

/* ======================== AUTH GATE (LOGIN / REGISTER / OAUTH) ======================== */

export function AuthGate({
  status,
  locale,
  langPref,
  onChangeLang,
  onAuthenticated,
  onOpenAbout,
}: {
  status: AuthStatus;
  locale: Locale;
  langPref: LangPref;
  onChangeLang: (p: LangPref) => void;
  onAuthenticated: (user: UserProfile) => void;
  onOpenAbout: () => void;
}) {
  const s = t(locale);
  const allowRegister = !status.public_demo;
  const [mode, setMode] = useState<"login" | "register">(status.has_users || !allowRegister ? "login" : "register");
  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const mapAuthError = (raw: string): string => {
    if (locale === "tr") {
      if (raw.includes("weak_password")) return "Şifre en az 8 karakter olmalıdır.";
      if (raw.includes("invalid_identity")) return "Geçerli bir e-posta ve kullanıcı adı girin.";
      if (raw.includes("user_exists")) return "Bu e-posta veya kullanıcı adı zaten kayıtlı.";
      if (raw.includes("rate_limited")) return "Çok fazla hatalı deneme yapıldı. Lütfen birkaç dakika bekleyin.";
      if (raw.includes("invalid_credentials")) return "Kullanıcı bilgisi veya şifre hatalı.";
    } else {
      if (raw.includes("weak_password")) return "Password must be at least 8 characters.";
      if (raw.includes("invalid_identity")) return "Enter a valid email address and username.";
      if (raw.includes("user_exists")) return "Email or username is already registered.";
      if (raw.includes("rate_limited")) return "Too many failed attempts. Please wait a few minutes.";
      if (raw.includes("invalid_credentials")) return "Invalid username/email or password.";
    }
    return raw;
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const endpoint = mode === "register" ? "/api/auth/register" : "/api/auth/login";
      const payload =
        mode === "register"
          ? { email, username, password, preferred_lang: langPref }
          : { identifier, password, client_type: "web" };
      const r = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const body = await r.json().catch(() => ({ detail: r.statusText }));
      if (!r.ok) throw new Error(body.detail ?? r.statusText);
      onAuthenticated(body.user);
    } catch (ex) {
      setErr(mapAuthError(ex instanceof Error ? ex.message : String(ex)));
    } finally {
      setBusy(false);
    }
  };

  const loginDemo = async () => {
    setBusy(true);
    setErr(null);
    try {
      const r = await fetch("/api/auth/demo-login", { method: "POST" });
      const body = await r.json().catch(() => ({ detail: r.statusText }));
      if (!r.ok) throw new Error(body.detail ?? r.statusText);
      onAuthenticated(body.user);
    } catch (ex) {
      setErr(mapAuthError(ex instanceof Error ? ex.message : String(ex)));
    } finally {
      setBusy(false);
    }
  };

  const hasOauth = status.oauth.github || status.oauth.google;

  return (
    <div className="auth-screen">
      <div className="auth-lang-corner">
        <IconGlobe />
        <select
          value={langPref}
          onChange={(e) => onChangeLang(e.target.value as LangPref)}
          aria-label="Language"
        >
          <option value="en">English</option>
          <option value="tr">Türkçe</option>
          <option value="auto">{s.langAuto}</option>
        </select>
      </div>

      <div className="auth-card">
        <div className="auth-brand">
          <span className="brand-icon"><BrandMark /></span>
          <span>justforuser</span>
        </div>

        <h2>{status.has_users || !allowRegister ? s.authWelcomeLogin : s.authWelcomeCreate}</h2>
        <p className="muted auth-sub">{status.has_users || !allowRegister ? s.authSubLogin : s.authSubCreate}</p>

        {status.demo_login_enabled && (
          <div className="demo-access-box">
            <button type="button" className="demo-access-btn" onClick={loginDemo} disabled={busy}>
              <span>{s.demoPreviewBtn}</span>
              <span>→</span>
            </button>
            <div className="demo-access-hint muted">{s.demoPreviewHint}</div>
          </div>
        )}

        {status.has_users && allowRegister && (
          <div className="subtabs compact auth-tabs">
            <button className={mode === "login" ? "on" : ""} onClick={() => { setMode("login"); setErr(null); }}>
              {s.tabSignIn}
            </button>
            <button className={mode === "register" ? "on" : ""} onClick={() => { setMode("register"); setErr(null); }}>
              {s.tabRegister}
            </button>
          </div>
        )}

        <form className="auth-form" onSubmit={submit} autoComplete="off">
          {mode === "register" ? (
            <>
              <label>
                <span>{s.labelEmail}</span>
                <input
                  type="email"
                  name="jfu_reg_email"
                  autoComplete="off"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="user@example.com"
                />
              </label>
              <label>
                <span>{s.labelUsername}</span>
                <input
                  type="text"
                  name="jfu_reg_user"
                  autoComplete="off"
                  required
                  minLength={2}
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="username"
                />
              </label>
            </>
          ) : (
            <label>
              <span>{s.labelIdentifier}</span>
              <input
                type="text"
                name="jfu_login_ident"
                autoComplete="off"
                required
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder="username or user@example.com"
              />
            </label>
          )}

          <label>
            <span>{s.labelPassword}</span>
            <input
              type="password"
              name="jfu_auth_pw"
              autoComplete="new-password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
            />
          </label>

          {err && <div className="auth-err">{err}</div>}

          <button type="submit" className="btn-primary auth-submit" disabled={busy}>
            <IconLock />
            <span>{mode === "register" ? s.btnRegister : s.btnLogin}</span>
          </button>
        </form>

        <div className="oauth-divider">
          <span>{s.oauthDivider}</span>
        </div>

        <div className="oauth-buttons">
          <button
            type="button"
            className="btn-secondary"
            disabled={!status.oauth.github}
            onClick={() => {
              window.location.href = "/api/auth/oauth/github/start";
            }}
          >
            {s.oauthGithub}
          </button>
          <button
            type="button"
            className="btn-secondary"
            disabled={!status.oauth.google}
            onClick={() => {
              window.location.href = "/api/auth/oauth/google/start";
            }}
          >
            {s.oauthGoogle}
          </button>
        </div>
        {!hasOauth && <p className="oauth-hint muted">{s.oauthNotConfigured}</p>}
        <div className="auth-footer">
          <button type="button" className="auth-about muted" onClick={onOpenAbout}>
            {s.aboutTitle} · 0.4.0 · MIT
          </button>
        </div>
      </div>
    </div>
  );
}

/* ======================== SECURITY, TOKENS & AUDIT LOG VIEW ======================== */

export function SecurityView({
  user,
  locale,
  langPref,
  onChangeLang,
  onLogout,
}: {
  user: UserProfile;
  locale: Locale;
  langPref: LangPref;
  onChangeLang: (p: LangPref) => void;
  onLogout: () => void;
}) {
  const s = t(locale);
  const [tokens, setTokens] = useState<PatToken[]>([]);
  const [audit, setAudit] = useState<AuditResponse | null>(null);
  const [newLabel, setNewLabel] = useState("");
  const [freshToken, setFreshToken] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const isAdmin = user.role === "admin";

  const refreshAll = useCallback(async () => {
    const tr = await fetch("/api/auth/tokens");
    if (tr.ok) {
      const tb = await tr.json();
      setTokens(tb.tokens ?? []);
    }
    if (isAdmin) {
      const ar = await fetch("/api/auth/audit");
      if (ar.ok) {
        setAudit(await ar.json());
      }
    }
  }, [isAdmin]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  const createPat = async () => {
    const r = await fetch("/api/auth/tokens", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ label: newLabel || "VS Code Extension" }),
    });
    if (r.ok) {
      const created = await r.json();
      setFreshToken(created.token);
      setCopied(false);
      setNewLabel("");
      refreshAll();
    }
  };

  const revokePat = async (id: number) => {
    await fetch(`/api/auth/tokens/${id}`, { method: "DELETE" });
    refreshAll();
  };

  const copySecret = async () => {
    if (!freshToken) return;
    await navigator.clipboard.writeText(freshToken);
    setCopied(true);
  };

  return (
    <div className="audit-scroll">
      <div className="audit-container">
        <div className="audit-header">
          <div>
            <span className="eyebrow">SECURITY & IDENTITY</span>
            <h2>{s.secTitle}</h2>
            <p className="muted">{s.secSub}</p>
          </div>
          <div className="sec-account-bar">
            <div className="sec-user-badge">
              <b>{user.username}</b>
              <span className="mono muted">{user.email}</span>
            </div>
            <select
              className="lang-select"
              value={langPref}
              onChange={(e) => onChangeLang(e.target.value as LangPref)}
              title={s.langPrefLabel}
            >
              <option value="en">English</option>
              <option value="tr">Türkçe</option>
              <option value="auto">{s.langAuto}</option>
            </select>
            <button className="btn-ghost" onClick={onLogout}>
              {s.signOut}
            </button>
          </div>
        </div>

        {/* ---- PAT SECTION ---- */}
        <section className="audit-section">
          <h3>{s.patSectionTitle}</h3>
          <p className="muted small" style={{ marginBottom: 12 }}>{s.patSectionDesc}</p>

          <div className="pat-create-bar">
            <input
              placeholder={s.patPlaceholder}
              value={newLabel}
              onChange={(e) => setNewLabel(e.target.value)}
            />
            <button className="btn-primary" onClick={createPat}>
              {s.patCreateBtn}
            </button>
          </div>

          {freshToken && (
            <div className="pat-secret-banner">
              <div className="small">{s.patCopyNotice}</div>
              <div className="pat-secret-row">
                <code className="mono">{freshToken}</code>
                <button className="btn-secondary" onClick={copySecret}>
                  {copied ? s.patCopied : s.patCopyBtn}
                </button>
              </div>
            </div>
          )}

          {tokens.length > 0 && (
            <div className="audit-table" style={{ marginTop: 12 }}>
              {tokens.map((tk) => (
                <div key={tk.id} className="pat-row">
                  <div>
                    <b>{tk.label}</b>
                    <span className="mono muted"> · {tk.token_prefix}</span>
                  </div>
                  <div className="mono muted">
                    {tk.last_used_at ? `last: ${tk.last_used_at}` : s.patNeverUsed}
                  </div>
                  <div>
                    {tk.revoked_at ? (
                      <span className="sev-tag low">{s.patRevoked}</span>
                    ) : (
                      <button className="inline-btn" onClick={() => revokePat(tk.id)}>
                        {s.patRevoke}
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* ---- HASH-CHAINED AUDIT LOGS (ADMIN ONLY) ---- */}
        {isAdmin && (
        <section className="audit-section">
          <div className="sec-log-header">
            <h3>{s.auditChainTitle}</h3>
            <button className="btn-ghost" onClick={refreshAll}>
              <IconRefresh /> {s.refreshLogs}
            </button>
          </div>

          {audit && (
            <div className={audit.integrity.valid ? "chain-status ok" : "chain-status broken"}>
              <span className="mono">
                {audit.integrity.valid
                  ? s.chainValid(audit.integrity.checked_entries)
                  : s.chainBroken(audit.integrity.broken_at_id ?? 0)}
              </span>
              {audit.integrity.head_hash && (
                <span className="mono muted">HEAD: {audit.integrity.head_hash.slice(0, 20)}…</span>
              )}
            </div>
          )}

          <div className="audit-table">
            {audit?.entries.map((e) => (
              <div key={e.id} className="sec-log-row">
                <div className="mono muted">#{e.id} · {e.timestamp.replace("T", " ").slice(0, 19)}</div>
                <div>
                  <span className="kind-code">{e.client_type.toUpperCase()}</span>{" "}
                  <b>{e.event_type}</b>{" "}
                  <span className="muted">({e.actor})</span>
                </div>
                <div className="mono muted">
                  {Object.keys(e.meta).length > 0 ? JSON.stringify(e.meta) : e.ip_address ?? ""}
                </div>
                <div className="mono muted hash-col" title={`prev: ${e.prev_hash} -> hmac: ${e.entry_hash}`}>
                  {e.prev_hash.slice(0, 8)} → {e.entry_hash.slice(0, 10)}
                </div>
              </div>
            ))}
          </div>
        </section>
        )}
      </div>
    </div>
  );
}
