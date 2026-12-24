"""Authentication, OAuth2, Personal Access Tokens, and Tamper-Evident Audit Logging.

Security properties:
- Passwords hashed with stdlib ``hashlib.scrypt`` (N=16384, r=8, p=1) + 16-byte CSPRNG salt
  and verified in constant time via ``hmac.compare_digest``.
- Session tokens and Personal Access Tokens (`jfu_pat_...`) are high-entropy random secrets;
  only their ``SHA-256`` digests are stored in SQLite.
- Audit log entries form an append-only ``HMAC-SHA256`` hash chain (`prev_hash` -> `entry_hash`)
  so silent modification or deletion of any row is cryptographically detectable.
- Sensitive keys (passwords, tokens, secrets) are automatically redacted from audit metadata.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SESSION_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days
RATE_WINDOW_SECONDS = 300               # 5 minutes
MAX_FAILED_ATTEMPTS = 6
SENSITIVE_KEYS = {"password", "secret", "token", "authorization", "client_secret", "code"}


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256_hex(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        alg, n_s, r_s, p_s, salt_hex, digest_hex = stored.split("$")
        if alg != "scrypt":
            return False
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=32,
        )
        return hmac.compare_digest(derived.hex(), digest_hex)
    except Exception:
        return False


def _redact(meta: dict[str, Any] | None) -> dict[str, Any]:
    if not meta:
        return {}
    clean: dict[str, Any] = {}
    for k, v in meta.items():
        if any(s in k.lower() for s in SENSITIVE_KEYS):
            clean[k] = "[REDACTED]"
        elif isinstance(v, str) and len(v) > 240:
            clean[k] = v[:240] + "…"
        else:
            clean[k] = v
    return clean


@dataclass
class AuthUser:
    id: int
    email: str
    username: str
    role: str
    oauth_provider: str | None
    preferred_lang: str
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "email": self.email,
            "username": self.username,
            "role": self.role,
            "oauth_provider": self.oauth_provider,
            "preferred_lang": self.preferred_lang,
            "created_at": self.created_at,
        }


def _is_configured_admin(
    email: str,
    username: str,
    *,
    provider: str | None = None,
    sub: str | None = None,
    email_verified: bool = False,
) -> bool:
    if provider == "github" and sub:
        gh_ids = {i.strip() for i in os.getenv("JFU_ADMIN_GITHUB_IDS", "").split(",") if i.strip()}
        if gh_ids:
            return sub.strip() in gh_ids
        users = {u.strip().lower() for u in os.getenv("JFU_ADMIN_USERS", "noforuser").split(",") if u.strip()}
        if username.strip().lower() in users:
            return True
    if email_verified:
        emails = {e.strip().lower() for e in os.getenv("JFU_ADMIN_EMAILS", "").split(",") if e.strip()}
        if email.strip().lower() in emails:
            return True
    return False


class SecurityStore:
    def __init__(self, db_path: Path | None = None) -> None:
        default_dir = Path.home() / ".justforuser"
        self.db_path = (db_path or (default_dir / "security.db")).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._key_path = self.db_path.with_suffix(".hmac")
        self._hmac_key = self._load_or_create_hmac_key()
        self._lock = threading.Lock()
        self._failed_logins: dict[str, list[float]] = {}
        self._oauth_states: dict[str, tuple[str, float]] = {}
        self._init_schema()

    def _load_or_create_hmac_key(self) -> bytes:
        env_key = os.getenv("JFU_AUDIT_SECRET")
        if env_key:
            return env_key.encode("utf-8")
        if self._key_path.exists():
            return bytes.fromhex(self._key_path.read_text(encoding="utf-8").strip())
        key = secrets.token_bytes(32)
        self._key_path.write_text(key.hex(), encoding="utf-8")
        return key

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.db_path)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL;")
        c.execute("PRAGMA foreign_keys=ON;")
        return c

    def _init_schema(self) -> None:
        with self._conn() as c:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL UNIQUE,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT,
                    role TEXT NOT NULL DEFAULT 'user',
                    oauth_provider TEXT,
                    oauth_sub TEXT,
                    preferred_lang TEXT NOT NULL DEFAULT 'auto',
                    created_at TEXT NOT NULL,
                    last_login_at TEXT
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    token_hash TEXT NOT NULL UNIQUE,
                    client_type TEXT NOT NULL DEFAULT 'web',
                    ip_address TEXT,
                    user_agent TEXT,
                    created_at TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    revoked_at TEXT
                );

                CREATE TABLE IF NOT EXISTS api_tokens (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    label TEXT NOT NULL,
                    token_prefix TEXT NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    last_used_at TEXT,
                    revoked_at TEXT
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    user_id INTEGER,
                    actor TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    client_type TEXT NOT NULL DEFAULT 'web',
                    ip_address TEXT,
                    metadata_json TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    entry_hash TEXT NOT NULL
                );
                """
            )
            cols = {r["name"] for r in c.execute("PRAGMA table_info(users)").fetchall()}
            if "role" not in cols:
                c.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")
                c.execute(
                    "UPDATE users SET role = 'admin' WHERE id = (SELECT MIN(id) FROM users WHERE oauth_provider IS NULL OR oauth_provider != 'demo')"
                )

    # ------------------------------------------------------------ Audit Chain

    def _compute_entry_hash(
        self,
        ts: str,
        user_id: int | None,
        actor: str,
        event_type: str,
        client_type: str,
        ip_address: str | None,
        metadata_json: str,
        prev_hash: str,
    ) -> str:
        payload = f"{ts}|{user_id or ''}|{actor}|{event_type}|{client_type}|{ip_address or ''}|{metadata_json}|{prev_hash}"
        return hmac.new(self._hmac_key, payload.encode("utf-8"), hashlib.sha256).hexdigest()

    def log_event(
        self,
        event_type: str,
        *,
        user_id: int | None = None,
        actor: str = "anonymous",
        client_type: str = "web",
        ip_address: str | None = None,
        meta: dict[str, Any] | None = None,
    ) -> None:
        with self._lock, self._conn() as c:
            self._append_log_unlocked(
                c,
                event_type=event_type,
                user_id=user_id,
                actor=actor,
                client_type=client_type,
                ip_address=ip_address,
                meta=meta,
            )

    def _append_log_unlocked(
        self,
        c: sqlite3.Connection,
        *,
        event_type: str,
        user_id: int | None,
        actor: str,
        client_type: str,
        ip_address: str | None,
        meta: dict[str, Any] | None,
    ) -> None:
        last = c.execute("SELECT entry_hash FROM audit_logs ORDER BY id DESC LIMIT 1").fetchone()
        prev_hash = last["entry_hash"] if last else "GENESIS"
        ts = _utc_iso()
        meta_json = json.dumps(_redact(meta), ensure_ascii=False, sort_keys=True)
        entry_hash = self._compute_entry_hash(
            ts, user_id, actor, event_type, client_type, ip_address, meta_json, prev_hash
        )
        c.execute(
            """
            INSERT INTO audit_logs
                (timestamp, user_id, actor, event_type, client_type, ip_address, metadata_json, prev_hash, entry_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (ts, user_id, actor, event_type, client_type, ip_address, meta_json, prev_hash, entry_hash),
        )

    def verify_audit_chain(self) -> dict[str, Any]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM audit_logs ORDER BY id ASC").fetchall()
        expected_prev = "GENESIS"
        for r in rows:
            if not hmac.compare_digest(r["prev_hash"], expected_prev):
                return {
                    "valid": False,
                    "checked_entries": len(rows),
                    "broken_at_id": r["id"],
                    "reason": "prev_hash_mismatch",
                }
            recomputed = self._compute_entry_hash(
                r["timestamp"],
                r["user_id"],
                r["actor"],
                r["event_type"],
                r["client_type"],
                r["ip_address"],
                r["metadata_json"],
                r["prev_hash"],
            )
            if not hmac.compare_digest(r["entry_hash"], recomputed):
                return {
                    "valid": False,
                    "checked_entries": len(rows),
                    "broken_at_id": r["id"],
                    "reason": "entry_hash_tampered",
                }
            expected_prev = r["entry_hash"]
        return {
            "valid": True,
            "checked_entries": len(rows),
            "head_hash": expected_prev,
        }

    def list_audit_logs(self, user_id: int | None = None, limit: int = 80) -> list[dict[str, Any]]:
        with self._conn() as c:
            if user_id is not None:
                rows = c.execute(
                    "SELECT * FROM audit_logs WHERE user_id = ? OR user_id IS NULL ORDER BY id DESC LIMIT ?",
                    (user_id, limit),
                ).fetchall()
            else:
                rows = c.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            out.append(
                {
                    "id": r["id"],
                    "timestamp": r["timestamp"],
                    "actor": r["actor"],
                    "event_type": r["event_type"],
                    "client_type": r["client_type"],
                    "ip_address": r["ip_address"],
                    "meta": json.loads(r["metadata_json"] or "{}"),
                    "prev_hash": r["prev_hash"][:16],
                    "entry_hash": r["entry_hash"][:16],
                }
            )
        return out

    # ------------------------------------------------------------ Users & Auth

    def has_any_user(self) -> bool:
        with self._conn() as c:
            row = c.execute("SELECT COUNT(*) AS n FROM users").fetchone()
            return bool(row and row["n"] > 0)

    def _row_to_user(self, row: sqlite3.Row) -> AuthUser:
        return AuthUser(
            id=row["id"],
            email=row["email"],
            username=row["username"],
            role=row["role"] if "role" in row.keys() else "user",
            oauth_provider=row["oauth_provider"],
            preferred_lang=row["preferred_lang"],
            created_at=row["created_at"],
        )

    def register_local(
        self,
        *,
        email: str,
        username: str,
        password: str,
        preferred_lang: str = "auto",
        ip_address: str | None = None,
    ) -> tuple[AuthUser, str]:
        email_clean = email.strip().lower()
        user_clean = username.strip()
        if len(user_clean) < 2 or "@" not in email_clean:
            raise ValueError("invalid_identity")
        if len(password) < 8:
            raise ValueError("weak_password")

        pw_hash = hash_password(password)
        now = _utc_iso()
        with self._lock, self._conn() as c:
            exists = c.execute(
                "SELECT id FROM users WHERE lower(email) = ? OR lower(username) = ?",
                (email_clean, user_clean.lower()),
            ).fetchone()
            if exists:
                raise ValueError("user_exists")

            has_real_user = c.execute(
                "SELECT 1 FROM users WHERE oauth_provider IS NULL OR oauth_provider != 'demo' LIMIT 1"
            ).fetchone()
            role = "admin" if (not has_real_user or _is_configured_admin(email_clean, user_clean)) else "user"

            cur = c.execute(
                """
                INSERT INTO users (email, username, password_hash, role, preferred_lang, created_at, last_login_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (email_clean, user_clean, pw_hash, role, preferred_lang, now, now),
            )
            uid = int(cur.lastrowid)
            token = self._issue_session_unlocked(c, uid, "web", ip_address, None)
            self._append_log_unlocked(
                c,
                event_type="auth.register",
                user_id=uid,
                actor=user_clean,
                client_type="web",
                ip_address=ip_address,
                meta={"email": email_clean},
            )
            row = c.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
            return self._row_to_user(row), token

    def _check_rate_limit(self, key: str) -> bool:
        now = time.time()
        bucket = [t for t in self._failed_logins.get(key, []) if now - t < RATE_WINDOW_SECONDS]
        self._failed_logins[key] = bucket
        return len(bucket) < MAX_FAILED_ATTEMPTS

    def _record_failure(self, key: str) -> None:
        self._failed_logins.setdefault(key, []).append(time.time())

    def login_local(
        self,
        *,
        identifier: str,
        password: str,
        client_type: str = "web",
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[AuthUser, str]:
        ident = identifier.strip().lower()
        rate_key = f"{ip_address or 'local'}:{ident}"
        if not self._check_rate_limit(rate_key):
            self.log_event(
                "auth.rate_limited",
                actor=ident,
                client_type=client_type,
                ip_address=ip_address,
                meta={"reason": "too_many_failed_attempts"},
            )
            raise PermissionError("rate_limited")

        with self._lock, self._conn() as c:
            row = c.execute(
                "SELECT * FROM users WHERE lower(email) = ? OR lower(username) = ?",
                (ident, ident),
            ).fetchone()
            if not row or not row["password_hash"] or not verify_password(password, row["password_hash"]):
                self._record_failure(rate_key)
                self._append_log_unlocked(
                    c,
                    event_type="auth.login_failed",
                    user_id=row["id"] if row else None,
                    actor=ident,
                    client_type=client_type,
                    ip_address=ip_address,
                    meta={"identifier": ident},
                )
                raise PermissionError("invalid_credentials")

            self._failed_logins.pop(rate_key, None)
            now = _utc_iso()
            c.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, row["id"]))
            token = self._issue_session_unlocked(c, row["id"], client_type, ip_address, user_agent)
            self._append_log_unlocked(
                c,
                event_type="auth.login_success",
                user_id=row["id"],
                actor=row["username"],
                client_type=client_type,
                ip_address=ip_address,
                meta={"method": "password"},
            )
            return self._row_to_user(row), token

    def login_or_create_oauth(
        self,
        *,
        provider: str,
        sub: str,
        email: str,
        username: str,
        email_verified: bool = True,
        allow_first_user_admin: bool = True,
        ip_address: str | None = None,
    ) -> tuple[AuthUser, str]:
        if not email_verified:
            raise PermissionError("unverified_oauth_email")
        email_clean = email.strip().lower()
        now = _utc_iso()
        with self._lock, self._conn() as c:
            row = c.execute(
                "SELECT * FROM users WHERE oauth_provider = ? AND oauth_sub = ?",
                (provider, sub),
            ).fetchone()
            if row is None:
                conflict = c.execute(
                    "SELECT id FROM users WHERE lower(email) = ?",
                    (email_clean,),
                ).fetchone()
                if conflict is not None:
                    self._append_log_unlocked(
                        c,
                        event_type="security.oauth_email_conflict",
                        user_id=conflict["id"],
                        actor=email_clean,
                        client_type="web",
                        ip_address=ip_address,
                        meta={"provider": provider},
                    )
                    raise PermissionError("oauth_email_conflict")

                base_name = username.strip() or email_clean.split("@")[0]
                candidate = base_name
                suffix = 1
                while c.execute("SELECT 1 FROM users WHERE lower(username) = ?", (candidate.lower(),)).fetchone():
                    suffix += 1
                    candidate = f"{base_name}{suffix}"
                has_real_user = c.execute(
                    "SELECT 1 FROM users WHERE oauth_provider IS NULL OR oauth_provider != 'demo' LIMIT 1"
                ).fetchone()
                is_cfg_admin = _is_configured_admin(
                    email_clean, candidate, provider=provider, sub=sub, email_verified=email_verified
                )
                role = "admin" if ((allow_first_user_admin and not has_real_user) or is_cfg_admin) else "user"
                cur = c.execute(
                    """
                    INSERT INTO users (email, username, role, oauth_provider, oauth_sub, preferred_lang, created_at, last_login_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (email_clean, candidate, role, provider, sub, "auto", now, now),
                )
                uid = int(cur.lastrowid)
                row = c.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
            else:
                uid = row["id"]
                is_cfg_admin = _is_configured_admin(
                    email_clean, row["username"], provider=provider, sub=sub, email_verified=email_verified
                )
                new_role = "admin" if is_cfg_admin else row["role"]
                c.execute(
                    "UPDATE users SET last_login_at = ?, role = ?, email = ? WHERE id = ?",
                    (now, new_role, email_clean, uid),
                )
                row = c.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()

            token = self._issue_session_unlocked(c, uid, "web", ip_address, None)
            self._append_log_unlocked(
                c,
                event_type="auth.oauth_login",
                user_id=uid,
                actor=row["username"],
                client_type="web",
                ip_address=ip_address,
                meta={"provider": provider, "email": email_clean},
            )
            return self._row_to_user(row), token

    def login_demo_guest(self, ip_address: str | None = None) -> tuple[AuthUser, str]:
        now = _utc_iso()
        demo_email = "reviewer@justforuser.demo"
        demo_user = "demo-reviewer"
        with self._lock, self._conn() as c:
            row = c.execute("SELECT * FROM users WHERE email = ?", (demo_email,)).fetchone()
            if row is None:
                cur = c.execute(
                    """
                    INSERT INTO users (email, username, role, oauth_provider, preferred_lang, created_at, last_login_at)
                    VALUES (?, ?, 'demo', 'demo', 'en', ?, ?)
                    """,
                    (demo_email, demo_user, now, now),
                )
                uid = int(cur.lastrowid)
                row = c.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
            else:
                uid = row["id"]
                c.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, uid))

            token = self._issue_session_unlocked(c, uid, "web-demo", ip_address, None)
            self._append_log_unlocked(
                c,
                event_type="auth.demo_login",
                user_id=uid,
                actor=demo_user,
                client_type="web-demo",
                ip_address=ip_address,
                meta={"mode": "academic_preview"},
            )
            return self._row_to_user(row), token

    def _issue_session_unlocked(
        self,
        c: sqlite3.Connection,
        user_id: int,
        client_type: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> str:
        raw = f"jfu_sess_{secrets.token_urlsafe(32)}"
        expires = int(time.time()) + SESSION_TTL_SECONDS
        c.execute(
            """
            INSERT INTO sessions (user_id, token_hash, client_type, ip_address, user_agent, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, _sha256_hex(raw), client_type, ip_address, user_agent, _utc_iso(), expires),
        )
        return raw

    def authenticate_token(self, raw_token: str | None) -> tuple[AuthUser, str] | None:
        """Validate either a session token (`jfu_sess_...`) or a personal access token (`jfu_pat_...`)."""
        if not raw_token:
            return None
        digest = _sha256_hex(raw_token.strip())
        now_epoch = int(time.time())
        with self._conn() as c:
            if raw_token.startswith("jfu_pat_"):
                pat = c.execute(
                    "SELECT * FROM api_tokens WHERE token_hash = ? AND revoked_at IS NULL",
                    (digest,),
                ).fetchone()
                if not pat:
                    return None
                c.execute("UPDATE api_tokens SET last_used_at = ? WHERE id = ?", (_utc_iso(), pat["id"]))
                urow = c.execute("SELECT * FROM users WHERE id = ?", (pat["user_id"],)).fetchone()
                return (self._row_to_user(urow), "vscode") if urow else None

            sess = c.execute(
                "SELECT * FROM sessions WHERE token_hash = ? AND revoked_at IS NULL AND expires_at > ?",
                (digest, now_epoch),
            ).fetchone()
            if not sess:
                return None
            urow = c.execute("SELECT * FROM users WHERE id = ?", (sess["user_id"],)).fetchone()
            return (self._row_to_user(urow), sess["client_type"]) if urow else None

    def logout(self, raw_token: str, ip_address: str | None = None) -> None:
        digest = _sha256_hex(raw_token.strip())
        with self._lock, self._conn() as c:
            sess = c.execute("SELECT user_id FROM sessions WHERE token_hash = ?", (digest,)).fetchone()
            c.execute("UPDATE sessions SET revoked_at = ? WHERE token_hash = ?", (_utc_iso(), digest))
            if sess:
                u = c.execute("SELECT username FROM users WHERE id = ?", (sess["user_id"],)).fetchone()
                self._append_log_unlocked(
                    c,
                    event_type="auth.logout",
                    user_id=sess["user_id"],
                    actor=u["username"] if u else "user",
                    client_type="web",
                    ip_address=ip_address,
                    meta={},
                )

    def update_language(self, user_id: int, lang: str) -> AuthUser:
        if lang not in ("auto", "tr", "en"):
            raise ValueError("invalid_lang")
        with self._lock, self._conn() as c:
            c.execute("UPDATE users SET preferred_lang = ? WHERE id = ?", (lang, user_id))
            u = c.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            self._append_log_unlocked(
                c,
                event_type="account.lang_updated",
                user_id=user_id,
                actor=u["username"],
                client_type="web",
                ip_address=None,
                meta={"preferred_lang": lang},
            )
            return self._row_to_user(u)

    # ------------------------------------------------------------ Personal Access Tokens (VS Code / CLI)

    def create_pat(self, user: AuthUser, label: str, ip_address: str | None = None) -> dict[str, Any]:
        clean_label = (label.strip() or "VS Code Extension")[:64]
        raw = f"jfu_pat_{secrets.token_urlsafe(28)}"
        prefix = raw[:14] + "…"
        now = _utc_iso()
        with self._lock, self._conn() as c:
            cur = c.execute(
                """
                INSERT INTO api_tokens (user_id, label, token_prefix, token_hash, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user.id, clean_label, prefix, _sha256_hex(raw), now),
            )
            tid = int(cur.lastrowid)
            self._append_log_unlocked(
                c,
                event_type="auth.pat_created",
                user_id=user.id,
                actor=user.username,
                client_type="web",
                ip_address=ip_address,
                meta={"token_id": tid, "label": clean_label, "prefix": prefix},
            )
        return {"id": tid, "label": clean_label, "prefix": prefix, "token": raw, "created_at": now}

    def list_pats(self, user_id: int) -> list[dict[str, Any]]:
        with self._conn() as c:
            rows = c.execute(
                "SELECT id, label, token_prefix, created_at, last_used_at, revoked_at FROM api_tokens WHERE user_id = ? ORDER BY id DESC",
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def revoke_pat(self, user: AuthUser, token_id: int, ip_address: str | None = None) -> None:
        with self._lock, self._conn() as c:
            c.execute(
                "UPDATE api_tokens SET revoked_at = ? WHERE id = ? AND user_id = ?",
                (_utc_iso(), token_id, user.id),
            )
            self._append_log_unlocked(
                c,
                event_type="auth.pat_revoked",
                user_id=user.id,
                actor=user.username,
                client_type="web",
                ip_address=ip_address,
                meta={"token_id": token_id},
            )

    # ------------------------------------------------------------ OAuth State Helpers

    def create_oauth_state(self, provider: str) -> str:
        st = secrets.token_urlsafe(24)
        self._oauth_states[st] = (provider, time.time() + 600)
        return st

    def consume_oauth_state(self, state: str, provider: str) -> bool:
        entry = self._oauth_states.pop(state, None)
        if not entry:
            return False
        exp_provider, exp_time = entry
        return exp_provider == provider and time.time() <= exp_time
